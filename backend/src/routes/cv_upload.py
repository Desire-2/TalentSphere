"""
CV upload, OCR extraction, AI parsing, and reviewed profile autofill routes.

Two flows coexist:

* the legacy `/cv-extract` → `/cv-parse` → `/cv-autofill` chain, kept for
  compatibility with the older job-seeker profile page;
* the reviewed flow (`/cv/imports/...`), which stores an upload as a private,
  pending `CvImport` and only writes profile data after the candidate explicitly
  approves individual review items. The reviewed flow is the one used by the
  career workspace and never writes during extraction/parsing.
"""
from datetime import date, datetime
import hashlib
import io
import json
import logging
import os
import re
import uuid
import zipfile
from xml.etree import ElementTree
from typing import Any, Dict, List, Optional

import pdfplumber
import pytesseract
from PIL import Image, UnidentifiedImageError
from flask import Blueprint, jsonify, request, send_file
from werkzeug.utils import secure_filename

from src.models.opportunity_platform import CvImport, ProfileFieldProvenance
from src.models.user import JobSeekerProfile, db
from src.models.profile_extensions import (
    Award,
    Certification,
    Education,
    Language,
    ProfessionalMembership,
    Project,
    VolunteerExperience,
    WorkExperience,
)
from src.routes.auth import role_required, token_required
from src.routes.profile_extensions import _invalidate_complete_profile_cache
from src.services.opportunity_service import json_load, record_audit

try:
    from google import genai
except ImportError:
    genai = None

try:
    from json_repair import repair_json
except ImportError:
    repair_json = None


cv_upload_bp = Blueprint('cv_upload', __name__)
logger = logging.getLogger(__name__)

MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {'.pdf', '.docx', '.png', '.jpg', '.jpeg', '.tif', '.tiff', '.webp', '.bmp'}

# Signatures are checked in addition to the extension so a renamed executable
# cannot be processed as a document.
_FILE_SIGNATURES = {
    '.pdf': (b'%PDF',),
    '.docx': (b'PK\x03\x04',),
    '.png': (b'\x89PNG\r\n\x1a\n',),
    '.jpg': (b'\xff\xd8\xff',),
    '.jpeg': (b'\xff\xd8\xff',),
    '.tif': (b'II*\x00', b'MM\x00*'),
    '.tiff': (b'II*\x00', b'MM\x00*'),
    '.webp': (b'RIFF',),
    '.bmp': (b'BM',),
}

GEMINI_SYSTEM_PROMPT = """
You are an expert resume parser for a professional job portal. Extract structured profile information from the provided CV/resume text and return ONLY a valid JSON object with no markdown, no explanation, no preamble.

Map extracted data to this exact JSON structure:

{
  "personal_info": {
    "first_name": "",
    "last_name": "",
    "email": "",
    "phone": "",
    "location": "",
    "linkedin_url": "",
    "github_url": "",
    "portfolio_url": "",
    "website_url": ""
  },
  "professional_summary": {
    "summary": ""
  },
  "job_preferences": {
    "desired_job_title": "",
    "employment_type": "",
    "preferred_location": "",
    "salary_expectation": "",
    "availability": ""
  },
  "work_experience": [
    {
      "job_title": "",
      "company": "",
      "location": "",
      "start_date": "",
      "end_date": "",
      "is_current": false,
      "description": ""
    }
  ],
  "education": [
    {
      "degree": "",
      "field_of_study": "",
      "institution": "",
      "location": "",
      "start_date": "",
      "end_date": "",
      "gpa": "",
      "description": ""
    }
  ],
  "certifications": [
    {
      "name": "",
      "issuing_organization": "",
      "issue_date": "",
      "expiry_date": "",
      "credential_id": "",
      "credential_url": ""
    }
  ],
  "skills": {
    "technical_skills": [],
    "soft_skills": [],
    "languages_of_work": []
  },
  "projects": [
    {
      "name": "",
      "description": "",
      "technologies_used": "",
      "start_date": "",
      "end_date": "",
      "project_url": "",
      "github_url": ""
    }
  ],
  "awards": [
    {
      "title": "",
      "issuer": "",
      "date": "",
      "description": ""
    }
  ],
  "languages": [
    {
      "language": "",
      "proficiency": ""
    }
  ],
  "volunteer_experience": [
    {
      "role": "",
      "organization": "",
      "start_date": "",
      "end_date": "",
      "description": ""
    }
  ],
  "professional_memberships": [
    {
      "organization": "",
      "role": "",
      "start_date": "",
      "end_date": ""
    }
  ]
}

Rules:
- Return ONLY the JSON object, nothing else
- Use empty string "" for missing text fields
- Use empty array [] for missing list fields
- Use false for missing boolean fields
- Dates should be in YYYY-MM format when possible (e.g., "2022-06"), or YYYY if only year is available
- For is_current work experience: set to true if the role has no end date or says "Present"
- Extract ALL work experiences, education entries, certifications, projects found
- For skills, separate clearly technical (tools, languages, frameworks) from soft skills (communication, leadership)
- proficiency for languages should be one of: "Native", "Fluent", "Advanced", "Intermediate", "Basic"
""".strip()


def _normalize_text(raw_text: str) -> str:
    text = (raw_text or "").replace("\x00", " ")
    text = text.encode('utf-8', errors='ignore').decode('utf-8', errors='ignore')
    text = re.sub(r'\r\n?', '\n', text)
    text = re.sub(r'[\t\f\v]+', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r' {2,}', ' ', text)
    return text.strip()


def _extract_json_object(text: str) -> Optional[str]:
    if not text:
        return None

    cleaned = text.strip()
    if cleaned.startswith('{') and cleaned.endswith('}'):
        return cleaned

    code_block_match = re.search(r'```(?:json)?\s*(\{.*\})\s*```', cleaned, flags=re.DOTALL)
    if code_block_match:
        return code_block_match.group(1).strip()

    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start != -1 and end != -1 and end > start:
        return cleaned[start:end + 1].strip()

    return None


def _parse_model_json(response_text: str) -> Optional[Dict[str, Any]]:
    json_candidate = _extract_json_object(response_text) or response_text

    try:
        return json.loads(json_candidate)
    except json.JSONDecodeError:
        if repair_json is None:
            return None
        try:
            repaired = repair_json(json_candidate)
            return json.loads(repaired)
        except Exception:
            return None


def _response_to_text(response: Any) -> str:
    """Extract response text safely from different Gemini SDK response shapes."""
    try:
        text = getattr(response, 'text', None)
        if text:
            return str(text)
    except Exception:
        pass

    try:
        candidates = getattr(response, 'candidates', None) or []
        parts: List[str] = []
        for candidate in candidates:
            content = getattr(candidate, 'content', None)
            response_parts = getattr(content, 'parts', None) or []
            for part in response_parts:
                part_text = getattr(part, 'text', None)
                if part_text:
                    parts.append(str(part_text))
        if parts:
            return '\n'.join(parts)
    except Exception:
        pass

    return ''


def _truncate_for_parse(text: str, max_chars: int = 28000) -> str:
    """Trim very large OCR text to keep model output stable and JSON-complete."""
    if len(text) <= max_chars:
        return text
    head = text[: max_chars // 2]
    tail = text[-(max_chars // 2):]
    return f"{head}\n\n[...TRUNCATED FOR PARSING...]\n\n{tail}"


def _gemini_generate_json(client: Any, model_name: str, prompt: str) -> Any:
    """Attempt JSON-native generation first, then fallback to plain config."""
    base_config = {
        'temperature': 0.1,
        'max_output_tokens': 4096,
    }
    json_config = {
        **base_config,
        'response_mime_type': 'application/json',
    }

    try:
        return client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=json_config,
        )
    except TypeError:
        # Older SDK/runtime combinations may reject response_mime_type.
        return client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=base_config,
        )


def _parse_date(value: Any) -> Optional[date]:
    if not value:
        return None

    value_str = str(value).strip()
    if not value_str:
        return None

    lowered = value_str.lower()
    if lowered in {'present', 'current', 'now', 'ongoing'}:
        return None

    # Accept common resume date spellings: YYYY, YYYY-MM, YYYY-MM-DD,
    # Mon YYYY, Month YYYY, MM/YYYY and YYYY/MM.
    formats = (
        '%Y-%m-%d', '%Y-%m', '%Y',
        '%b %Y', '%B %Y', '%b, %Y', '%B, %Y',
        '%m/%Y', '%m-%Y', '%Y/%m', '%Y.%m',
    )
    for fmt in formats:
        try:
            parsed = datetime.strptime(value_str, fmt)
            if fmt == '%Y':
                return date(parsed.year, 1, 1)
            if fmt in ('%Y-%m', '%Y/%m', '%Y.%m', '%m/%Y', '%m-%Y'):
                return date(parsed.year, parsed.month, 1)
            return parsed.date()
        except ValueError:
            continue

    # Handle ISO timestamps too.
    try:
        return datetime.fromisoformat(value_str.replace('Z', '+00:00')).date()
    except ValueError:
        return None


def _to_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        parts = [part.strip() for part in re.split(r',|\n|;', value)]
        return [part for part in parts if part]
    return []


def _normalize_proficiency(value: Any) -> str:
    mapping = {
        'native': 'Native',
        'fluent': 'Fluent',
        'advanced': 'Advanced',
        'intermediate': 'Intermediate',
        'basic': 'Basic',
    }
    normalized = str(value or '').strip().lower()
    return mapping.get(normalized, 'Intermediate')


def _safe_salary_to_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    value_str = str(value).strip()
    if not value_str:
        return None
    match = re.search(r'([0-9]+(?:\.[0-9]+)?)\s*([kKmM])?', value_str.replace(',', ''))
    if not match:
        return None
    try:
        number = float(match.group(1))
    except ValueError:
        return None
    suffix = (match.group(2) or '').lower()
    if suffix == 'k':
        number *= 1000
    elif suffix == 'm':
        number *= 1000000
    return int(round(number))


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _json_array_or_empty(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return []
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        except Exception:
            return _to_list(value)
    return []


def _get_or_create_job_seeker_profile(current_user):
    profile = current_user.job_seeker_profile
    if not profile:
        profile = JobSeekerProfile(user_id=current_user.id)
        db.session.add(profile)
    return profile


def _extract_text_from_pdf(file_storage) -> Dict[str, Any]:
    pages_text: List[str] = []
    page_count = 0

    file_storage.stream.seek(0)
    with pdfplumber.open(file_storage.stream) as pdf:
        page_count = len(pdf.pages)
        for page in pdf.pages:
            page_text = page.extract_text() or ''
            if page_text.strip():
                pages_text.append(page_text)

    merged_text = _normalize_text('\n\n'.join(pages_text))
    return {
        'extracted_text': merged_text,
        'char_count': len(merged_text),
        'pages': page_count,
    }


def _extract_text_from_image(file_storage) -> Dict[str, Any]:
    file_storage.stream.seek(0)
    with Image.open(file_storage.stream) as image:
        extracted_text = pytesseract.image_to_string(image)

    normalized = _normalize_text(extracted_text)
    return {
        'extracted_text': normalized,
        'char_count': len(normalized),
        'pages': 1,
    }


def _date_range_from_text(raw: Any):
    """Convert a resume date string into (start, end, is_current)."""
    text = str(raw or '').strip()
    if not text:
        return '', '', False
    try:
        from src.services.resume_intelligence.text import parse_date_ranges
        ranges = parse_date_ranges(text)
    except Exception:
        ranges = []
    if ranges:
        first = ranges[0]
        start_year, start_month = first['start']
        start = f'{start_year:04d}-{start_month:02d}'
        end_info = first.get('end')
        if end_info is None:
            return start, '', True
        end_year, end_month = end_info
        return start, f'{end_year:04d}-{end_month:02d}', False
    year_match = re.search(r'(?:19|20)\d{2}', text)
    if year_match:
        lowered = text.lower()
        is_current = any(word in lowered for word in ('present', 'current', 'ongoing', 'now', 'today'))
        return year_match.group(0), '', is_current
    return text, '', False


def _entry_description(entry: Dict[str, Any]) -> str:
    pieces: List[str] = []
    text = str(entry.get('text') or '').strip()
    if text:
        pieces.append(text)
    for bullet in entry.get('bullets') or []:
        bullet_text = bullet.get('text') if isinstance(bullet, dict) else bullet
        bullet_text = str(bullet_text or '').strip()
        if bullet_text:
            pieces.append(f'• {bullet_text}')
    return '\n'.join(pieces).strip()


def _extract_language_items(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Parse free-form language section entries into {language, proficiency}."""
    tokens: List[str] = []
    for entry in entries:
        for key in ('heading', 'subheading', 'text'):
            value = str(entry.get(key) or '').strip()
            if value:
                tokens.extend(re.split(r'[,;\n·|]+', value))
        for bullet in entry.get('bullets') or []:
            bullet_text = bullet.get('text') if isinstance(bullet, dict) else bullet
            if str(bullet_text or '').strip():
                tokens.extend(re.split(r'[,;\n·|]+', str(bullet_text)))
    languages: List[Dict[str, Any]] = []
    seen = set()
    proficiency_words = {'native', 'fluent', 'advanced', 'intermediate', 'basic'}
    for raw_token in tokens:
        token = raw_token.strip(' -–—•\t\r')
        if not token or len(token) > 80:
            continue
        language = token
        proficiency = 'Intermediate'
        match = re.match(r'^(.+?)\s*[\(:\-–—]\s*([A-Za-z]+)\s*\)?$', token)
        if match and match.group(2).strip().lower() in proficiency_words:
            language = match.group(1).strip()
            proficiency = match.group(2).strip().capitalize()
        else:
            words = token.split()
            if len(words) > 1 and words[-1].strip('(),').lower() in proficiency_words:
                language = ' '.join(words[:-1]).strip(' ,-–—()')
                proficiency = words[-1].strip('(),').capitalize()
        if not language or len(language) > 60:
            continue
        key = language.lower()
        if key in seen:
            continue
        seen.add(key)
        languages.append({'language': language, 'proficiency': proficiency})
    return languages


def _resume_content_to_profile_parse(content: Any) -> Dict[str, Any]:
    """Map the deterministic resume parser output ({header, sections}) into the
    flat profile schema that build_review_items and _apply_cv_decisions consume.

    Without this conversion the deterministic parser (used whenever Gemini is
    unavailable) produced review_items = [] and the candidate saw "No reviewable
    items detected" even though text extraction succeeded.
    """
    content = content if isinstance(content, dict) else {}
    header = content.get('header') if isinstance(content.get('header'), dict) else {}
    links = [str(link).strip() for link in (header.get('links') or []) if str(link).strip()]

    def find_link(predicate):
        return next((link for link in links if predicate(link.lower())), '')

    linkedin_url = find_link(lambda value: 'linkedin.com' in value)
    github_url = find_link(lambda value: 'github.com' in value)
    website_url = find_link(lambda value: 'linkedin.com' not in value and 'github.com' not in value)

    full_name = re.sub(r'\s+', ' ', str(header.get('name') or '').strip())
    name_parts = full_name.split(' ') if full_name else []
    first_name = name_parts[0] if name_parts else ''
    last_name = ' '.join(name_parts[1:]) if len(name_parts) > 1 else ''

    parsed: Dict[str, Any] = {
        'personal_info': {
            'first_name': first_name,
            'last_name': last_name,
            'email': str(header.get('email') or '').strip(),
            'phone': str(header.get('phone') or '').strip(),
            'location': str(header.get('location') or '').strip(),
            'linkedin_url': linkedin_url,
            'github_url': github_url,
            'portfolio_url': website_url,
            'website_url': '',
        },
        'professional_summary': {'summary': ''},
        'job_preferences': {
            'desired_job_title': str(header.get('professional_title') or '').strip(),
            'employment_type': '',
            'preferred_location': '',
            'salary_expectation': '',
            'availability': '',
        },
        'work_experience': [],
        'education': [],
        'certifications': [],
        'skills': {'technical_skills': [], 'soft_skills': [], 'languages_of_work': []},
        'projects': [],
        'awards': [],
        'languages': [],
        'volunteer_experience': [],
        'professional_memberships': [],
    }

    summary_parts: List[str] = []
    for section in content.get('sections') or []:
        if not isinstance(section, dict):
            continue
        section_type = str(section.get('type') or '').strip().lower()
        entries = [entry for entry in (section.get('entries') or []) if isinstance(entry, dict)]

        if section_type == 'summary':
            for entry in entries:
                text = _entry_description(entry)
                if text:
                    summary_parts.append(text)
        elif section_type in ('skills', 'technical_skills', 'soft_skills'):
            for entry in entries:
                heading = str(entry.get('heading') or '').strip()
                label = _normalise_key(heading)
                values = _to_list(_entry_description(entry))
                if not values:
                    continue
                if 'language' in label:
                    bucket = parsed['skills']['languages_of_work']
                elif 'soft' in label or section_type == 'soft_skills':
                    bucket = parsed['skills']['soft_skills']
                else:
                    bucket = parsed['skills']['technical_skills']
                for value in values:
                    if value and value not in bucket:
                        bucket.append(value)
        elif section_type in ('experience', 'work_experience'):
            for entry in entries:
                heading = str(entry.get('heading') or '').strip()
                subheading = str(entry.get('subheading') or '').strip()
                start, end, is_current = _date_range_from_text(entry.get('dates'))
                description = _entry_description(entry)
                if not any((heading, subheading, description, start)):
                    continue
                # Continuation line split into its own entry (no company/date):
                # merge it into the previous role rather than proposing a bogus job.
                if parsed['work_experience'] and not start and not subheading:
                    continuation = '\n'.join(part for part in (heading, description) if part)
                    if continuation:
                        previous = parsed['work_experience'][-1]
                        previous['description'] = '\n'.join(
                            part for part in (previous.get('description'), continuation) if part
                        )
                    continue
                parsed['work_experience'].append({
                    'job_title': heading,
                    'company': subheading,
                    'location': str(entry.get('location') or '').strip(),
                    'start_date': start,
                    'end_date': end,
                    'is_current': is_current,
                    'description': description,
                })
        elif section_type == 'education':
            for entry in entries:
                heading = str(entry.get('heading') or '').strip()
                subheading = str(entry.get('subheading') or '').strip()
                start, end, _ = _date_range_from_text(entry.get('dates'))
                description = _entry_description(entry)
                if not any((heading, subheading, description)):
                    continue
                gpa_match = re.search(r'\bgpa\b\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)', ' '.join((heading, description)), re.I)
                if parsed['education'] and not start and not subheading:
                    # Continuation (e.g. "GPA: 3.8") belongs to the previous degree.
                    previous = parsed['education'][-1]
                    continuation = '\n'.join(part for part in (heading, description) if part)
                    previous['description'] = '\n'.join(
                        part for part in (previous.get('description'), continuation) if part
                    )
                    if gpa_match and not previous.get('gpa'):
                        previous['gpa'] = gpa_match.group(1)
                    continue
                parsed['education'].append({
                    'degree': heading,
                    'institution': subheading,
                    'field_of_study': '',
                    'location': str(entry.get('location') or '').strip(),
                    'start_date': start,
                    'end_date': end,
                    'gpa': gpa_match.group(1) if gpa_match else '',
                    'description': description,
                })
        elif section_type == 'certifications':
            for entry in entries:
                heading = str(entry.get('heading') or '').strip()
                subheading = str(entry.get('subheading') or '').strip()
                start, end, _ = _date_range_from_text(entry.get('dates'))
                if not (heading or subheading):
                    continue
                parsed['certifications'].append({
                    'name': heading or subheading,
                    'issuing_organization': subheading if heading else '',
                    'issue_date': start,
                    'expiry_date': end,
                    'credential_id': '',
                    'credential_url': '',
                })
        elif section_type == 'projects':
            for entry in entries:
                heading = str(entry.get('heading') or '').strip()
                subheading = str(entry.get('subheading') or '').strip()
                description = _entry_description(entry)
                if not any((heading, subheading, description)):
                    continue
                start, end, _ = _date_range_from_text(entry.get('dates'))
                parsed['projects'].append({
                    'name': heading or subheading or 'Project',
                    'description': description or subheading or heading,
                    'technologies_used': [],
                    'start_date': start,
                    'end_date': end,
                    'project_url': '',
                    'github_url': '',
                })
        elif section_type == 'awards':
            for entry in entries:
                heading = str(entry.get('heading') or '').strip()
                subheading = str(entry.get('subheading') or '').strip()
                start, _, _ = _date_range_from_text(entry.get('dates'))
                description = _entry_description(entry)
                if not any((heading, subheading, description)):
                    continue
                parsed['awards'].append({
                    'title': heading or subheading,
                    'issuer': subheading if heading else '',
                    'date': start,
                    'description': description,
                })
        elif section_type == 'languages':
            parsed['languages'].extend(_extract_language_items(entries))
        elif section_type in ('volunteer', 'volunteer_experience'):
            for entry in entries:
                heading = str(entry.get('heading') or '').strip()
                subheading = str(entry.get('subheading') or '').strip()
                start, end, is_current = _date_range_from_text(entry.get('dates'))
                description = _entry_description(entry)
                if not any((heading, subheading, description)):
                    continue
                parsed['volunteer_experience'].append({
                    'role': heading,
                    'organization': subheading,
                    'start_date': start,
                    'end_date': end,
                    'is_current': is_current,
                    'description': description,
                })
        elif section_type in ('memberships', 'professional_memberships'):
            for entry in entries:
                heading = str(entry.get('heading') or '').strip()
                subheading = str(entry.get('subheading') or '').strip()
                start, end, _ = _date_range_from_text(entry.get('dates'))
                if not (heading or subheading):
                    continue
                parsed['professional_memberships'].append({
                    'organization': heading or subheading,
                    'role': subheading if heading else '',
                    'start_date': start,
                    'end_date': end,
                })

    summary = ' '.join(part for part in summary_parts if part).strip()
    parsed['professional_summary']['summary'] = summary[:2500]
    return parsed


def _has_meaningful_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(_has_meaningful_value(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_meaningful_value(item) for item in value)
    return True


def _parse_with_gemini(extracted_text: str, max_attempts: int = 2) -> Optional[Dict[str, Any]]:
    """Try Gemini parsing only. Returns None when unavailable or all attempts fail."""
    if genai is None:
        return None
    api_key = os.getenv('GEMINI_API_KEY')
    if not api_key:
        return None

    client = genai.Client(api_key=api_key)

    safe_text = _truncate_for_parse(extracted_text)
    configured_model = os.getenv('GEMINI_MODEL')
    model_candidates: List[str] = []
    for candidate in (configured_model, 'gemini-2.5-flash', 'gemini-2.5-flash-lite', 'gemini-2.0-flash'):
        if candidate and candidate not in model_candidates:
            model_candidates.append(candidate)
    last_error = ''

    prompt = f"""{GEMINI_SYSTEM_PROMPT}

CV TEXT:
{safe_text}
"""

    for attempt in range(max_attempts):
        for model_name in model_candidates:
            try:
                response = _gemini_generate_json(client, model_name, prompt)
                response_text = _response_to_text(response)
                parsed_json = _parse_model_json(response_text)
                if parsed_json and isinstance(parsed_json, dict):
                    return parsed_json
                last_error = f"Model {model_name} returned unparsable response"
            except Exception as model_error:
                last_error = f"Model {model_name} failed: {str(model_error)}"
                continue

        # Retry with stricter instruction on the final fallback pass.
        if attempt == 0:
            prompt = (
                f"{GEMINI_SYSTEM_PROMPT}\n\n"
                "IMPORTANT: Return strictly valid JSON only. No markdown, no comments, no trailing commas.\n\n"
                f"CV TEXT:\n{safe_text}"
            )

    if last_error:
        logger.warning("CV parse failed after Gemini retries: %s", last_error)

    return None


def _parse_cv_profile(extracted_text: str, max_attempts: int = 2):
    """Return (profile_parse_dict, parser_name, parser_metadata).

    Tries Gemini when configured, then always falls back to the deterministic
    parser so a successful text extraction never yields an empty review queue.
    """
    parsed = _parse_with_gemini(extracted_text, max_attempts=max_attempts)
    if parsed:
        return parsed, 'gemini', None
    from src.services.resume_intelligence.parser import parse_resume_text
    content, metadata = parse_resume_text(extracted_text)
    return _resume_content_to_profile_parse(content), 'deterministic', metadata


# ---------------------------------------------------------------------------
# Reviewed CV import flow
# ---------------------------------------------------------------------------

_PRIVATE_UPLOAD_SUBDIR = os.path.join('private', 'cv_uploads')


def _private_upload_dir(user_id):
    """Server-private storage. Never placed under a static/served directory."""
    instance_dir = os.path.abspath(
        os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'instance')
    )
    return os.path.join(instance_dir, _PRIVATE_UPLOAD_SUBDIR, str(user_id))


def _read_upload_bytes(uploaded):
    uploaded.stream.seek(0)
    payload = uploaded.read(MAX_UPLOAD_SIZE_BYTES + 1)
    uploaded.stream.seek(0)
    return payload


def _validate_upload(uploaded):
    """Return (extension, payload) or raise ValueError with a safe message."""
    filename = (uploaded.filename or '').strip()
    if not filename:
        raise ValueError('File name is missing.')
    extension = os.path.splitext(filename)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError('Unsupported file format. Use PDF, DOCX, PNG, JPG, JPEG, TIF, TIFF, WEBP or BMP.')
    payload = _read_upload_bytes(uploaded)
    if not payload:
        raise ValueError('The uploaded file is empty.')
    if len(payload) > MAX_UPLOAD_SIZE_BYTES:
        raise ValueError('File size exceeds 10MB limit.')
    signature = _FILE_SIGNATURES.get(extension, ())
    if signature and not any(payload.startswith(prefix) for prefix in signature):
        raise ValueError('File content does not match its extension.')
    return extension, payload


def _extract_text_from_docx(file_storage):
    """Extract paragraph/table text from a DOCX using only the stdlib."""
    file_storage.stream.seek(0)
    try:
        with zipfile.ZipFile(file_storage.stream) as archive:
            xml_payload = archive.read('word/document.xml')
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValueError('The DOCX file is invalid or has no document body.') from exc
    finally:
        file_storage.stream.seek(0)
    root = ElementTree.fromstring(xml_payload)
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    lines = []
    for paragraph in root.findall('.//w:p', ns):
        text = ''.join(node.text or '' for node in paragraph.findall('.//w:t', ns))
        if text.strip():
            lines.append(text.strip())
    return {'extracted_text': '\n'.join(lines), 'pages': None}


def _store_private_file(user_id, uploaded, payload, extension):
    directory = _private_upload_dir(user_id)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    safe_name = secure_filename(uploaded.filename or 'cv') or 'cv'
    stored_name = f'{uuid.uuid4().hex}-{safe_name[:80]}{extension}'
    path = os.path.join(directory, stored_name)
    # Restrictive permissions: the file is only readable by the server process.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'wb') as handle:
        handle.write(payload)
    return path


def _confidence_for(value, required=None):
    if isinstance(value, dict):
        present = [v for v in value.values() if v not in (None, '', [], {})]
        ratio = len(present) / max(len(required or value) or 1, 1)
    elif isinstance(value, (list, tuple)):
        ratio = len([v for v in value if v not in (None, '')]) / max(len(value), 1)
    else:
        ratio = 1.0 if value not in (None, '') else 0.0
    if ratio >= 0.8:
        return 'high'
    if ratio >= 0.4:
        return 'medium'
    return 'low'


def _normalise_key(value):
    return re.sub(r'[^a-z0-9]+', '', str(value or '').lower())


def _record_identity(section, item):
    if section == 'work_experience':
        return (_normalise_key(item.get('company')), _normalise_key(item.get('job_title')),
                str(_parse_date(item.get('start_date')) or ''))
    if section == 'education':
        return (_normalise_key(item.get('institution')),
                _normalise_key(item.get('degree') or item.get('field_of_study')))
    if section == 'certifications':
        return (_normalise_key(item.get('name')), _normalise_key(item.get('issuing_organization')))
    if section == 'projects':
        return (_normalise_key(item.get('name')),)
    if section == 'awards':
        return (_normalise_key(item.get('title')), _normalise_key(item.get('issuer')))
    if section == 'languages':
        return (_normalise_key(item.get('language')),)
    if section == 'volunteer_experience':
        return (_normalise_key(item.get('organization')), _normalise_key(item.get('role')))
    if section == 'professional_memberships':
        return (_normalise_key(item.get('organization')),)
    return ()


def _record_summary(section, item):
    labels = {
        'work_experience': ('job_title', 'company'),
        'education': ('degree', 'institution'),
        'certifications': ('name', 'issuing_organization'),
        'projects': ('name',),
        'awards': ('title', 'issuer'),
        'languages': ('language',),
        'volunteer_experience': ('role', 'organization'),
        'professional_memberships': ('organization',),
    }
    keys = labels.get(section, ())
    return ' — '.join(str(item.get(key) or '') for key in keys if item.get(key)) or section


def _existing_records(user):
    """Existing profile records grouped by section, normalised to the same
    extraction schema used by build_review_items/_new_record so duplicate
    detection compares like with like."""
    return {
        'work_experience': [
            {
                'job_title': exp.get('job_title') or '',
                'company': exp.get('company_name') or '',
                'location': exp.get('company_location') or '',
                'start_date': exp.get('start_date') or '',
                'end_date': exp.get('end_date') or '',
                'is_current': bool(exp.get('is_current')),
                'description': exp.get('description') or '',
            }
            for exp in (row.to_dict() for row in user.work_experiences.all())
        ],
        'education': [
            {
                'degree': edu.get('degree_title') or edu.get('degree_type') or '',
                'institution': edu.get('institution_name') or '',
                'field_of_study': edu.get('field_of_study') or '',
                'location': edu.get('institution_location') or '',
                'start_date': edu.get('start_date') or '',
                'end_date': edu.get('end_date') or edu.get('graduation_date') or '',
                'gpa': edu.get('gpa'),
                'description': edu.get('description') or '',
            }
            for edu in (row.to_dict() for row in user.educations.all())
        ],
        'certifications': [
            {
                'name': cert.get('name') or '',
                'issuing_organization': cert.get('issuing_organization') or '',
                'issue_date': cert.get('issue_date') or '',
                'expiry_date': cert.get('expiry_date') or '',
                'credential_id': cert.get('credential_id') or '',
                'credential_url': cert.get('credential_url') or '',
            }
            for cert in (row.to_dict() for row in user.certifications.all())
        ],
        'projects': [
            {
                'name': project.get('name') or '',
                'description': project.get('description') or '',
                'technologies_used': project.get('technologies_used') or [],
                'start_date': project.get('start_date') or '',
                'end_date': project.get('end_date') or '',
                'project_url': project.get('project_url') or '',
                'github_url': project.get('github_url') or '',
            }
            for project in (row.to_dict() for row in user.projects.all())
        ],
        'awards': [
            {
                'title': award.get('title') or '',
                'issuer': award.get('issuer') or '',
                'date': award.get('date_received') or '',
                'description': award.get('description') or '',
            }
            for award in (row.to_dict() for row in user.awards.all())
        ],
        'languages': [
            {
                'language': language.get('language') or '',
                'proficiency': language.get('proficiency_level') or 'Intermediate',
            }
            for language in (row.to_dict() for row in user.languages.all())
        ],
        'volunteer_experience': [
            {
                'organization': exp.get('organization') or '',
                'role': exp.get('role') or '',
                'start_date': exp.get('start_date') or '',
                'end_date': exp.get('end_date') or '',
                'is_current': bool(exp.get('is_current')),
                'description': exp.get('description') or '',
            }
            for exp in (row.to_dict() for row in user.volunteer_experiences.all())
        ],
        'professional_memberships': [
            {
                'organization': membership.get('organization_name') or '',
                'role': membership.get('membership_type') or '',
                'start_date': membership.get('start_date') or '',
                'end_date': membership.get('end_date') or '',
            }
            for membership in (row.to_dict() for row in user.professional_memberships.all())
        ],
    }


def _record_fields(section, existing):
    """Fields worth comparing when deciding whether an extracted record differs."""
    mapping = {
        'work_experience': ('start_date', 'end_date', 'description', 'location'),
        'education': ('start_date', 'end_date', 'gpa', 'degree', 'field_of_study'),
        'certifications': ('issue_date', 'expiry_date', 'credential_id'),
        'projects': ('description', 'start_date', 'end_date'),
        'awards': ('date', 'description'),
        'languages': ('proficiency',),
        'volunteer_experience': ('start_date', 'end_date', 'description'),
        'professional_memberships': ('role', 'start_date', 'end_date'),
    }
    fields = mapping.get(section, ())
    return {field: existing.get(field) for field in fields}


def _comparable_value(value):
    """Normalise dates like 2020-01 vs 2020-01-01 before equality checks."""
    text = str(value or '').strip().lower()
    match = re.match(r'^(\d{4})-(\d{2})', text)
    if match:
        return f'{match.group(1)}-{match.group(2)}'
    return text


_SCALAR_SPECS = (
    ('personal_info', 'first_name', 'First name', 'user'),
    ('personal_info', 'last_name', 'Last name', 'user'),
    ('personal_info', 'email', 'Email address', 'user'),
    ('personal_info', 'phone', 'Phone number', 'user'),
    ('personal_info', 'location', 'Location', 'user'),
    ('personal_info', 'linkedin_url', 'LinkedIn URL', 'profile'),
    ('personal_info', 'github_url', 'GitHub URL', 'profile'),
    ('personal_info', 'portfolio_url', 'Portfolio URL', 'profile'),
    ('personal_info', 'website_url', 'Website URL', 'profile'),
    ('professional_summary', 'summary', 'Professional summary', 'profile'),
    ('job_preferences', 'desired_job_title', 'Desired job title', 'profile'),
    ('job_preferences', 'employment_type', 'Employment type', 'profile'),
    ('job_preferences', 'preferred_location', 'Preferred location', 'profile'),
    ('job_preferences', 'salary_expectation', 'Salary expectation', 'profile'),
    ('job_preferences', 'availability', 'Availability', 'profile'),
)

_LIST_SPECS = (
    ('skills', 'technical_skills', 'Technical skills', 'technical_skills'),
    ('skills', 'soft_skills', 'Soft skills', 'soft_skills'),
    ('skills', 'languages_of_work', 'Working languages', 'skills'),
)

_RECORD_SECTIONS = (
    'work_experience', 'education', 'certifications', 'projects',
    'awards', 'languages', 'volunteer_experience', 'professional_memberships',
)


def build_review_items(user, parsed_profile):
    """Compare extracted data with the current profile, without writing anything."""
    if not isinstance(parsed_profile, dict):
        parsed_profile = {}
    # Defensive: accept the resume-intelligence {header, sections} shape too.
    if 'sections' in parsed_profile and 'personal_info' not in parsed_profile:
        parsed_profile = _resume_content_to_profile_parse(parsed_profile)
    items = []
    profile = user.job_seeker_profile
    existing = _existing_records(user)

    for section, field, label, source in _SCALAR_SPECS:
        block = parsed_profile.get(section)
        if not isinstance(block, dict):
            continue
        value = str(block.get(field) or '').strip()
        if not value:
            continue
        if source == 'user':
            current = getattr(user, {'first_name': 'first_name', 'last_name': 'last_name',
                                     'email': 'email', 'phone': 'phone',
                                     'location': 'location'}[field], None)
        else:
            target = {'summary': 'professional_summary',
                      'desired_job_title': 'desired_position',
                      'employment_type': 'job_type_preference',
                      'preferred_location': 'preferred_location',
                      'salary_expectation': 'expected_salary',
                      'availability': 'availability'}[field] if section != 'personal_info' else field
            current = getattr(profile, target, None) if profile else None
        current = str(current or '').strip()
        if current and current.lower() == value.lower():
            conflict, note = 'duplicate', 'Already present on your profile.'
        elif current:
            conflict, note = 'overwrite', f'Your profile currently says: {current}'
        else:
            conflict, note = 'none', 'New information.'
        items.append({
            'id': f'{section}.{field}', 'section': section, 'field': field,
            'label': label, 'kind': 'scalar', 'value': value,
            'existing': current or None, 'conflict': conflict,
            'confidence': _confidence_for(value), 'note': note,
            'decision': 'skip' if conflict != 'none' else 'approve',
        })

    for section, field, label, target in _LIST_SPECS:
        block = parsed_profile.get(section)
        if not isinstance(block, dict):
            continue
        values = _to_list(block.get(field))
        if not values:
            continue
        current_list = _json_array_or_empty(getattr(profile, target, None) if profile else None)
        matches = [value for value in values
                   if any(value.lower() == existing_value.lower() for existing_value in current_list)]
        items.append({
            'id': f'{section}.{field}', 'section': section, 'field': field,
            'label': label, 'kind': 'list', 'value': values,
            'existing': current_list, 'conflict': 'duplicate' if len(matches) == len(values) else 'none',
            'confidence': _confidence_for(values),
            'note': f'{len(matches)} of {len(values)} already on your profile.' if matches else 'New skills.',
            'decision': 'skip' if len(matches) == len(values) else 'approve',
        })

    for section in _RECORD_SECTIONS:
        entries = parsed_profile.get(section) or []
        if not isinstance(entries, list):
            continue
        for index, raw in enumerate(entries):
            if not isinstance(raw, dict):
                continue
            item = dict(raw)
            identity = _record_identity(section, item)
            if not any(identity):
                continue
            matched = None
            conflict = 'none'
            for existing_item in existing[section]:
                if _record_identity(section, existing_item) == identity:
                    matched = existing_item
                    comparable = _record_fields(section, matched)
                    extracted_comparable = _record_fields(section, item)
                    same = all(
                        not extracted_comparable.get(key) or _comparable_value(extracted_comparable.get(key)) == _comparable_value(value)
                        for key, value in comparable.items() if value not in (None, '')
                    )
                    conflict = 'duplicate' if same else 'different'
                    break
            note = {
                'none': 'New record.',
                'duplicate': 'This record already exists; skipped by default.',
                'different': 'A similar record exists with different details.',
            }[conflict]
            items.append({
                'id': f'{section}#{index}', 'section': section, 'field': None,
                'label': _record_summary(section, item), 'kind': 'record',
                'value': item, 'existing': matched, 'conflict': conflict,
                'confidence': _confidence_for(item), 'note': note,
                'decision': 'skip' if conflict in ('duplicate', 'different') else 'approve',
            })
    return items


def _new_record(user_id, section, value):
    """Create an unsaved profile record from an approved review value."""
    value = dict(value)
    if section == 'work_experience':
        start = _parse_date(value.get('start_date'))
        if not (str(value.get('job_title') or '').strip() and str(value.get('company') or '').strip() and start):
            return None
        is_current = bool(value.get('is_current')) or str(value.get('end_date', '')).lower() in {'present', 'current', 'now'}
        return WorkExperience(
            user_id=user_id, job_title=str(value['job_title']).strip(),
            company_name=str(value['company']).strip(),
            company_location=(value.get('location') or '').strip() or None,
            start_date=start, end_date=None if is_current else _parse_date(value.get('end_date')),
            is_current=is_current, description=(value.get('description') or '').strip() or None,
        )
    if section == 'education':
        institution = (value.get('institution') or '').strip()
        if not institution:
            return None
        gpa = None
        try:
            gpa = float(value['gpa']) if str(value.get('gpa') or '').strip() else None
        except (TypeError, ValueError):
            gpa = None
        return Education(
            user_id=user_id, institution_name=institution,
            institution_location=(value.get('location') or '').strip() or None,
            degree_title=(value.get('degree') or '').strip() or None,
            field_of_study=(value.get('field_of_study') or '').strip() or None,
            start_date=_parse_date(value.get('start_date')), end_date=_parse_date(value.get('end_date')),
            graduation_date=_parse_date(value.get('end_date')), gpa=gpa,
            description=(value.get('description') or '').strip() or None,
        )
    if section == 'certifications':
        name, org = (value.get('name') or '').strip(), (value.get('issuing_organization') or '').strip()
        if not (name and org):
            return None
        return Certification(
            user_id=user_id, name=name, issuing_organization=org,
            issue_date=_parse_date(value.get('issue_date')), expiry_date=_parse_date(value.get('expiry_date')),
            credential_id=(value.get('credential_id') or '').strip() or None,
            credential_url=(value.get('credential_url') or '').strip() or None,
        )
    if section == 'projects':
        name, description = (value.get('name') or '').strip(), (value.get('description') or '').strip()
        if not (name and description):
            return None
        technologies = value.get('technologies_used')
        return Project(
            user_id=user_id, name=name, description=description,
            project_url=(value.get('project_url') or '').strip() or None,
            github_url=(value.get('github_url') or '').strip() or None,
            start_date=_parse_date(value.get('start_date')), end_date=_parse_date(value.get('end_date')),
            technologies_used=json.dumps(_to_list(technologies) if isinstance(technologies, str) else technologies or []),
        )
    if section == 'awards':
        title, issuer = (value.get('title') or '').strip(), (value.get('issuer') or '').strip()
        if not (title and issuer):
            return None
        return Award(user_id=user_id, title=title, issuer=issuer,
                     date_received=_parse_date(value.get('date')),
                     description=(value.get('description') or '').strip() or None)
    if section == 'languages':
        language = (value.get('language') or '').strip()
        if not language:
            return None
        return Language(user_id=user_id, language=language,
                        proficiency_level=_normalize_proficiency(value.get('proficiency')))
    if section == 'volunteer_experience':
        organization, role = (value.get('organization') or '').strip(), (value.get('role') or '').strip()
        if not (organization and role):
            return None
        return VolunteerExperience(
            user_id=user_id, organization=organization, role=role,
            start_date=_parse_date(value.get('start_date')), end_date=_parse_date(value.get('end_date')),
            is_current=str(value.get('end_date', '')).lower() in {'present', 'current', 'now'},
            description=(value.get('description') or '').strip() or None,
        )
    if section == 'professional_memberships':
        organization = (value.get('organization') or '').strip()
        if not organization:
            return None
        end_raw = str(value.get('end_date') or '').strip().lower()
        return ProfessionalMembership(
            user_id=user_id, organization_name=organization,
            membership_type=(value.get('role') or '').strip() or None,
            start_date=_parse_date(value.get('start_date')), end_date=_parse_date(value.get('end_date')),
            is_current=end_raw in {'', 'present', 'current', 'now'},
        )
    return None


def _apply_cv_decisions(current_user, cv_import, body):
    """Write only explicitly approved review items. Caller owns the DB transaction."""
    items = json_load(cv_import.review_items, [])
    by_id = {item['id']: item for item in items}
    decisions = body.get('decisions') or {}
    if not isinstance(decisions, dict):
        raise ValueError('decisions must be an object keyed by review item id.')
    approve_all = bool(body.get('approve_all'))
    if approve_all and not body.get('confirm_approve_all'):
        raise ValueError('Approving every item requires confirm_approve_all.')

    profile = _get_or_create_job_seeker_profile(current_user)
    existing = _existing_records(current_user)
    applied, skipped, rejected = [], [], []
    provenance_rows = []

    for item_id, item in by_id.items():
        decision = decisions.get(item_id) or {}
        if isinstance(decision, str):
            decision = {'action': decision}
        action = decision.get('action') or ('approve' if approve_all else item.get('decision', 'skip'))
        if action not in ('approve', 'skip', 'reject'):
            raise ValueError(f'Invalid decision for {item_id}.')
        if action == 'reject':
            item['decision'] = 'reject'
            rejected.append(item_id)
            continue
        if action == 'skip':
            item['decision'] = 'skip'
            skipped.append(item_id)
            continue

        value = decision.get('value', item.get('value'))
        if item['kind'] == 'record':
            if not isinstance(value, dict):
                item['decision'] = 'skip'
                item['note'] = 'Skipped: extracted record could not be read.'
                skipped.append(item_id)
                continue
            identity = _record_identity(item['section'], value)
            duplicate = any(
                _record_identity(item['section'], record) == identity and any(identity)
                for record in existing[item['section']]
            )
            if duplicate:
                item['decision'] = 'skip'
                item['note'] = 'Skipped: already exists on your profile.'
                skipped.append(item_id)
                continue
            record = _new_record(current_user.id, item['section'], value)
            if record is None:
                item['decision'] = 'skip'
                item['note'] = 'Skipped: required details are missing.'
                skipped.append(item_id)
                continue
            db.session.add(record)
            db.session.flush()
            existing[item['section']].append(dict(value))
            provenance_rows.append(ProfileFieldProvenance(
                user_id=current_user.id, cv_import_id=cv_import.id,
                entity_type=item['section'], entity_id=record.id,
                confidence=item.get('confidence'), source='cv_import', verified=False,
            ))
            item['decision'] = 'approve'
            applied.append(item_id)
        elif item['kind'] == 'list':
            target = {'technical_skills': 'technical_skills', 'soft_skills': 'soft_skills',
                      'languages_of_work': 'skills'}[item['field']]
            current_values = _json_array_or_empty(getattr(profile, target, None))
            merged = list(current_values)
            for candidate in _to_list(value):
                if not any(candidate.lower() == known.lower() for known in merged):
                    merged.append(candidate)
            if merged != current_values:
                setattr(profile, target, json.dumps(merged))
                provenance_rows.append(ProfileFieldProvenance(
                    user_id=current_user.id, cv_import_id=cv_import.id,
                    entity_type='scalar', field_path=f"{item['section']}.{item['field']}",
                    confidence=item.get('confidence'), source='cv_import', verified=False,
                ))
            item['decision'] = 'approve'
            applied.append(item_id)
        else:
            section, field = item['section'], item['field']
            text_value = str(value or '').strip()
            if not text_value:
                item['decision'] = 'skip'
                skipped.append(item_id)
                continue
            if section == 'personal_info':
                if field == 'email':
                    from src.models.user import User
                    other_owner = User.query.filter(
                        User.email == text_value,
                        User.id != current_user.id,
                    ).first()
                    if other_owner:
                        item['decision'] = 'skip'
                        item['note'] = 'Skipped: this email already belongs to another account.'
                        skipped.append(item_id)
                        continue
                setattr(current_user, field, text_value)
            else:
                target = {
                    'summary': 'professional_summary', 'desired_job_title': 'desired_position',
                    'employment_type': 'job_type_preference', 'preferred_location': 'preferred_location',
                    'salary_expectation': 'expected_salary', 'availability': 'availability',
                }[field]
                if field == 'salary_expectation':
                    parsed_salary = _safe_salary_to_int(text_value)
                    if parsed_salary is None:
                        item['decision'] = 'skip'
                        item['note'] = 'Skipped: salary could not be read as a number.'
                        skipped.append(item_id)
                        continue
                    setattr(profile, target, parsed_salary)
                else:
                    setattr(profile, target, text_value)
                if field == 'desired_job_title' and not profile.professional_title:
                    profile.professional_title = text_value
                if field == 'availability' and not profile.notice_period:
                    profile.notice_period = text_value
            provenance_rows.append(ProfileFieldProvenance(
                user_id=current_user.id, cv_import_id=cv_import.id,
                entity_type='scalar', field_path=f'{section}.{field}',
                confidence=item.get('confidence'), source='cv_import', verified=False,
            ))
            item['decision'] = 'approve'
            applied.append(item_id)

    for row in provenance_rows:
        db.session.add(row)
    cv_import.review_items = json.dumps(items, ensure_ascii=False)
    cv_import.reviewed_at = datetime.utcnow()
    cv_import.applied_at = datetime.utcnow()
    if applied and not skipped and not rejected:
        cv_import.status = 'applied'
    elif applied:
        cv_import.status = 'partially_applied'
    else:
        cv_import.status = 'rejected'
    cv_import.applied_summary = json.dumps({
        'applied': applied, 'skipped': skipped, 'rejected': rejected,
        'verified': False,
    }, ensure_ascii=False)
    current_user.updated_at = datetime.utcnow()
    profile.updated_at = datetime.utcnow()
    _invalidate_complete_profile_cache(current_user.id)
    record_audit(current_user.id, 'cv.import_applied', 'cv_import', cv_import.id,
                 {'applied': len(applied), 'skipped': len(skipped), 'rejected': len(rejected)})
    return json_load(cv_import.applied_summary, {})


@cv_upload_bp.route('/cv-extract', methods=['POST'])
@token_required
@role_required('job_seeker')
def cv_extract(current_user):
    try:
        uploaded = request.files.get('cv_file')
        if not uploaded:
            return jsonify({'error': 'cv_file is required.'}), 400

        if request.content_length and request.content_length > MAX_UPLOAD_SIZE_BYTES:
            return jsonify({'error': 'File size exceeds 10MB limit.'}), 413

        filename = (uploaded.filename or '').strip()
        if not filename:
            return jsonify({'error': 'File name is missing.'}), 400

        extension = os.path.splitext(filename)[1].lower()
        if extension not in ALLOWED_EXTENSIONS:
            return jsonify({'error': 'Unsupported file format. Use PDF, PNG, JPG, JPEG, TIF, TIFF, WEBP or BMP.'}), 400

        if extension == '.pdf':
            payload = _extract_text_from_pdf(uploaded)
        else:
            payload = _extract_text_from_image(uploaded)

        if not payload['extracted_text']:
            return jsonify({'error': 'No readable text found in the uploaded CV.'}), 422

        return jsonify(payload), 200
    except UnidentifiedImageError:
        return jsonify({'error': 'Could not read image file. Please upload a valid image.'}), 400
    except Exception as e:
        return jsonify({'error': 'Failed to extract text from CV.', 'details': str(e)}), 500


@cv_upload_bp.route('/cv-parse', methods=['POST'])
@token_required
@role_required('job_seeker')
def cv_parse(current_user):
    try:
        data = request.get_json() or {}
        extracted_text = _normalize_text(data.get('extracted_text', ''))

        if not extracted_text:
            return jsonify({'error': 'extracted_text is required.'}), 400

        parsed_profile, provider, _parser_metadata = _parse_cv_profile(extracted_text, max_attempts=2)
        if not parsed_profile or not _has_meaningful_value(parsed_profile):
            return jsonify({'error': 'Could not parse CV into valid profile JSON. Please review extracted text and try again.'}), 422

        return jsonify({
            'parsed_profile': parsed_profile,
            'parser': provider,
            'confidence_note': (
                'Extracted from CV via Gemini AI' if provider == 'gemini'
                else 'Extracted with the deterministic parser. Review before applying.'
            ),
        }), 200
    except RuntimeError as e:
        return jsonify({'error': str(e)}), 500
    except Exception as e:
        error_text = str(e)
        upper_error = error_text.upper()
        if '429' in error_text or 'RESOURCE_EXHAUSTED' in upper_error:
            return jsonify({'error': 'Gemini rate limit reached. Please wait and try again.'}), 429
        if '401' in error_text or '403' in error_text or 'API_KEY' in upper_error:
            return jsonify({'error': 'Gemini API authentication failed. Please check server GEMINI_API_KEY.'}), 500
        return jsonify({'error': 'Could not parse CV. Please fill manually.', 'details': error_text}), 422


@cv_upload_bp.route('/cv-autofill', methods=['POST'])
@token_required
@role_required('job_seeker')
def cv_autofill(current_user):
    try:
        body = request.get_json() or {}
        parsed_profile = body.get('parsed_profile', body)

        if not isinstance(parsed_profile, dict):
            return jsonify({'error': 'parsed_profile JSON object is required.'}), 400

        filled_sections: List[str] = []
        skipped_sections: List[str] = []

        personal_info = parsed_profile.get('personal_info') or {}
        profile = _get_or_create_job_seeker_profile(current_user)

        personal_changed = False
        for field_name, target in (
            ('first_name', 'first_name'),
            ('last_name', 'last_name'),
            ('email', 'email'),
            ('phone', 'phone'),
            ('location', 'location'),
        ):
            value = (personal_info.get(field_name) or '').strip()
            existing = getattr(current_user, target, None)
            if value and _is_blank(existing):
                setattr(current_user, target, value)
                personal_changed = True

        for field_name, target in (
            ('linkedin_url', 'linkedin_url'),
            ('github_url', 'github_url'),
            ('portfolio_url', 'portfolio_url'),
            ('website_url', 'website_url'),
        ):
            value = (personal_info.get(field_name) or '').strip()
            existing = getattr(profile, target, None)
            if value and _is_blank(existing):
                setattr(profile, target, value)
                personal_changed = True

        if personal_changed:
            filled_sections.append('personal_info')
        else:
            skipped_sections.append('personal_info')

        summary_obj = parsed_profile.get('professional_summary') or {}
        job_pref = parsed_profile.get('job_preferences') or {}
        skills_obj = parsed_profile.get('skills') or {}

        profile_changed = False
        summary_text = (summary_obj.get('summary') or '').strip()
        if summary_text:
            profile.professional_summary = summary_text
            profile_changed = True

        desired_title = (job_pref.get('desired_job_title') or '').strip()
        if desired_title and _is_blank(profile.desired_position):
            profile.desired_position = desired_title
            if _is_blank(profile.professional_title):
                profile.professional_title = desired_title
            profile_changed = True

        employment_type = (job_pref.get('employment_type') or '').strip()
        if employment_type and _is_blank(profile.job_type_preference):
            profile.job_type_preference = employment_type
            existing_job_types = _json_array_or_empty(profile.job_types)
            merged_job_types = sorted(set(existing_job_types + [employment_type]))
            profile.job_types = json.dumps(merged_job_types)
            profile_changed = True

        preferred_location = (job_pref.get('preferred_location') or '').strip()
        if preferred_location and _is_blank(profile.preferred_location):
            profile.preferred_location = preferred_location
            existing_pref_locations = _json_array_or_empty(profile.preferred_locations)
            merged_locations = sorted(set(existing_pref_locations + [preferred_location]))
            profile.preferred_locations = json.dumps(merged_locations)
            profile_changed = True

        availability = (job_pref.get('availability') or '').strip()
        if availability and _is_blank(profile.availability):
            profile.availability = availability
            if _is_blank(profile.notice_period):
                profile.notice_period = availability
            profile_changed = True

        salary_int = _safe_salary_to_int(job_pref.get('salary_expectation'))
        if salary_int is not None and profile.expected_salary is None:
            profile.expected_salary = salary_int
            profile_changed = True

        technical_skills = _to_list(skills_obj.get('technical_skills'))
        soft_skills = _to_list(skills_obj.get('soft_skills'))
        languages_of_work = _to_list(skills_obj.get('languages_of_work'))

        existing_technical = _json_array_or_empty(profile.technical_skills)
        existing_soft = _json_array_or_empty(profile.soft_skills)
        existing_all_skills = _json_array_or_empty(profile.skills)

        merged_technical = sorted(set(existing_technical + technical_skills))
        merged_soft = sorted(set(existing_soft + soft_skills))
        merged_all_skills = sorted(set(existing_all_skills + technical_skills + soft_skills + languages_of_work))

        if merged_technical != existing_technical:
            profile.technical_skills = json.dumps(merged_technical)
            profile_changed = True
        if merged_soft != existing_soft:
            profile.soft_skills = json.dumps(merged_soft)
            profile_changed = True

        if merged_all_skills != existing_all_skills:
            profile.skills = json.dumps(merged_all_skills)
            profile_changed = True

        if profile_changed:
            filled_sections.extend(['professional_summary', 'job_preferences', 'skills'])
        else:
            skipped_sections.extend(['professional_summary', 'job_preferences', 'skills'])

        experiences = parsed_profile.get('work_experience') or []
        created_experience = 0
        for item in experiences:
            if not isinstance(item, dict):
                continue

            job_title = (item.get('job_title') or '').strip()
            company = (item.get('company') or '').strip()
            start = _parse_date(item.get('start_date'))
            if not (job_title and company and start):
                continue

            is_current = bool(item.get('is_current')) or str(item.get('end_date', '')).strip().lower() in {'present', 'current', 'now'}
            work = WorkExperience(
                user_id=current_user.id,
                job_title=job_title,
                company_name=company,
                company_location=(item.get('location') or '').strip() or None,
                start_date=start,
                end_date=None if is_current else _parse_date(item.get('end_date')),
                is_current=is_current,
                description=(item.get('description') or '').strip() or None,
            )
            db.session.add(work)
            created_experience += 1

        if created_experience:
            filled_sections.append('work_experience')
        else:
            skipped_sections.append('work_experience')

        education_entries = parsed_profile.get('education') or []
        created_education = 0
        for item in education_entries:
            if not isinstance(item, dict):
                continue

            institution = (item.get('institution') or '').strip()
            if not institution:
                continue

            gpa_value = None
            gpa_raw = str(item.get('gpa') or '').strip()
            if gpa_raw:
                try:
                    gpa_value = float(gpa_raw)
                except ValueError:
                    gpa_value = None

            edu = Education(
                user_id=current_user.id,
                institution_name=institution,
                institution_location=(item.get('location') or '').strip() or None,
                degree_title=(item.get('degree') or '').strip() or None,
                field_of_study=(item.get('field_of_study') or '').strip() or None,
                start_date=_parse_date(item.get('start_date')),
                end_date=_parse_date(item.get('end_date')),
                graduation_date=_parse_date(item.get('end_date')),
                gpa=gpa_value,
                description=(item.get('description') or '').strip() or None,
            )
            db.session.add(edu)
            created_education += 1

        if created_education:
            filled_sections.append('education')
        else:
            skipped_sections.append('education')

        cert_entries = parsed_profile.get('certifications') or []
        created_certifications = 0
        for item in cert_entries:
            if not isinstance(item, dict):
                continue

            name = (item.get('name') or '').strip()
            org = (item.get('issuing_organization') or '').strip()
            if not (name and org):
                continue

            cert = Certification(
                user_id=current_user.id,
                name=name,
                issuing_organization=org,
                issue_date=_parse_date(item.get('issue_date')),
                expiry_date=_parse_date(item.get('expiry_date')),
                credential_id=(item.get('credential_id') or '').strip() or None,
                credential_url=(item.get('credential_url') or '').strip() or None,
            )
            db.session.add(cert)
            created_certifications += 1

        if created_certifications:
            filled_sections.append('certifications')
        else:
            skipped_sections.append('certifications')

        project_entries = parsed_profile.get('projects') or []
        created_projects = 0
        for item in project_entries:
            if not isinstance(item, dict):
                continue

            name = (item.get('name') or '').strip()
            description = (item.get('description') or '').strip()
            if not (name and description):
                continue

            project = Project(
                user_id=current_user.id,
                name=name,
                description=description,
                project_url=(item.get('project_url') or '').strip() or None,
                github_url=(item.get('github_url') or '').strip() or None,
                start_date=_parse_date(item.get('start_date')),
                end_date=_parse_date(item.get('end_date')),
                technologies_used=json.dumps(_to_list(item.get('technologies_used'))),
            )
            db.session.add(project)
            created_projects += 1

        if created_projects:
            filled_sections.append('projects')
        else:
            skipped_sections.append('projects')

        award_entries = parsed_profile.get('awards') or []
        created_awards = 0
        for item in award_entries:
            if not isinstance(item, dict):
                continue

            title = (item.get('title') or '').strip()
            issuer = (item.get('issuer') or '').strip()
            if not (title and issuer):
                continue

            award = Award(
                user_id=current_user.id,
                title=title,
                issuer=issuer,
                date_received=_parse_date(item.get('date')),
                description=(item.get('description') or '').strip() or None,
            )
            db.session.add(award)
            created_awards += 1

        if created_awards:
            filled_sections.append('awards')
        else:
            skipped_sections.append('awards')

        language_entries = parsed_profile.get('languages') or []
        created_languages = 0
        for item in language_entries:
            if not isinstance(item, dict):
                continue

            language_name = (item.get('language') or '').strip()
            if not language_name:
                continue

            language = Language(
                user_id=current_user.id,
                language=language_name,
                proficiency_level=_normalize_proficiency(item.get('proficiency')),
            )
            db.session.add(language)
            created_languages += 1

        if created_languages:
            filled_sections.append('languages')
        else:
            skipped_sections.append('languages')

        volunteer_entries = parsed_profile.get('volunteer_experience') or []
        created_volunteer = 0
        for item in volunteer_entries:
            if not isinstance(item, dict):
                continue

            organization = (item.get('organization') or '').strip()
            role = (item.get('role') or '').strip()
            if not (organization and role):
                continue

            volunteer = VolunteerExperience(
                user_id=current_user.id,
                organization=organization,
                role=role,
                start_date=_parse_date(item.get('start_date')),
                end_date=_parse_date(item.get('end_date')),
                description=(item.get('description') or '').strip() or None,
                is_current=str(item.get('end_date', '')).strip().lower() in {'present', 'current', 'now'},
            )
            db.session.add(volunteer)
            created_volunteer += 1

        if created_volunteer:
            filled_sections.append('volunteer_experience')
        else:
            skipped_sections.append('volunteer_experience')

        membership_entries = parsed_profile.get('professional_memberships') or []
        created_memberships = 0
        for item in membership_entries:
            if not isinstance(item, dict):
                continue

            organization = (item.get('organization') or '').strip()
            if not organization:
                continue

            membership = ProfessionalMembership(
                user_id=current_user.id,
                organization_name=organization,
                membership_type=(item.get('role') or '').strip() or None,
                start_date=_parse_date(item.get('start_date')),
                end_date=_parse_date(item.get('end_date')),
                is_current=str(item.get('end_date', '')).strip().lower() in {'', 'present', 'current', 'now'},
            )
            db.session.add(membership)
            created_memberships += 1

        if created_memberships:
            filled_sections.append('professional_memberships')
        else:
            skipped_sections.append('professional_memberships')

        current_user.updated_at = datetime.utcnow()
        profile.updated_at = datetime.utcnow()
        db.session.commit()
        _invalidate_complete_profile_cache(current_user.id)

        unique_filled = sorted(set(filled_sections))
        unique_skipped = sorted(set(skipped_sections) - set(unique_filled))

        return jsonify({
            'success': True,
            'filled_sections': unique_filled,
            'skipped_sections': unique_skipped,
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to auto-fill profile from CV.', 'details': str(e)}), 500


# ---------------------------------------------------------------------------
# Reviewed CV import endpoints
# ---------------------------------------------------------------------------

def _own_import(current_user, import_id):
    cv_import = db.session.get(CvImport, import_id)
    if not cv_import or cv_import.user_id != current_user.id:
        return None
    return cv_import


@cv_upload_bp.route('/cv/imports', methods=['POST'])
@token_required
@role_required('job_seeker')
def create_cv_import(current_user):
    """Upload and analyse a CV. This NEVER changes the profile."""
    uploaded = request.files.get('cv_file') or request.files.get('file')
    if not uploaded:
        return jsonify({'error': 'cv_file is required.'}), 400
    try:
        extension, payload = _validate_upload(uploaded)
    except ValueError as exc:
        status = 413 if '10MB' in str(exc) else 400
        return jsonify({'error': str(exc)}), status

    cv_import = CvImport(
        user_id=current_user.id, status='pending_review',
        original_filename=(uploaded.filename or 'cv')[:300],
        mime_type=uploaded.mimetype or '', file_size=len(payload),
        file_checksum=hashlib.sha256(payload).hexdigest(),
        provenance=json.dumps({'parser': 'pending', 'confidence': None, 'verified': False}),
    )
    stored_path = _store_private_file(current_user.id, uploaded, payload, extension)
    cv_import.stored_path = stored_path

    try:
        if extension == '.pdf':
            # pdfplumber needs a stream with a seekable pointer.
            uploaded.stream.seek(0)
            extraction = _extract_text_from_pdf(uploaded)
        elif extension == '.docx':
            extraction = _extract_text_from_docx(uploaded)
        else:
            uploaded.stream.seek(0)
            extraction = _extract_text_from_image(uploaded)
        extracted_text = _normalize_text(extraction.get('extracted_text', ''))
        if not extracted_text:
            cv_import.status = 'rejected'
            cv_import.error = 'No readable text found in the uploaded CV.'
            db.session.add(cv_import)
            db.session.commit()
            return jsonify({'error': cv_import.error, 'import': cv_import.to_dict()}), 422

        parsed, provider, parser_metadata = _parse_cv_profile(extracted_text, max_attempts=2)
        items = build_review_items(current_user, parsed)
        cv_import.extracted_text = extracted_text[:100000]
        cv_import.parsed_profile = json.dumps(parsed, ensure_ascii=False)
        cv_import.review_items = json.dumps(items, ensure_ascii=False)
        provenance_confidence = 'derived-from-extracted-text'
        if provider == 'deterministic' and isinstance(parser_metadata, dict):
            provenance_confidence = parser_metadata.get('confidence', provenance_confidence)
        cv_import.provenance = json.dumps({
            'parser': provider,
            'model': (
                os.getenv('GEMINI_MODEL', 'gemini-2.5-flash') if provider == 'gemini'
                else (parser_metadata or {}).get('parser_version') if isinstance(parser_metadata, dict) else None
            ),
            'confidence': provenance_confidence,
            'verified': False,
            'extracted_at': datetime.utcnow().isoformat(),
            'review_item_count': len(items),
        }, ensure_ascii=False)
        db.session.add(cv_import)
        db.session.commit()
        record_audit(current_user.id, 'cv.import_created', 'cv_import', cv_import.id,
                     {'filename': cv_import.original_filename, 'parser': provider})
        return jsonify({'success': True, 'import': cv_import.to_dict(include_text=True)}), 201
    except (ValueError, UnidentifiedImageError) as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        db.session.rollback()
        logger.exception('CV import failed')
        return jsonify({'error': 'CV processing failed. You can retry or enter details manually.',
                        'details': str(exc)[:300]}), 500


@cv_upload_bp.route('/cv/imports', methods=['GET'])
@token_required
@role_required('job_seeker')
def list_cv_imports(current_user):
    rows = CvImport.query.filter_by(user_id=current_user.id).order_by(CvImport.created_at.desc()).all()
    return jsonify({'success': True, 'items': [row.to_dict() for row in rows], 'total': len(rows)})


@cv_upload_bp.route('/cv/imports/<int:import_id>', methods=['GET'])
@token_required
@role_required('job_seeker')
def get_cv_import(current_user, import_id):
    cv_import = _own_import(current_user, import_id)
    if not cv_import:
        return jsonify({'error': 'CV import not found.'}), 404
    return jsonify({'success': True, 'import': cv_import.to_dict(include_text=True)})


@cv_upload_bp.route('/cv/imports/<int:import_id>/review', methods=['POST'])
@token_required
@role_required('job_seeker')
def review_cv_import(current_user, import_id):
    """Record review decisions without touching the profile."""
    cv_import = _own_import(current_user, import_id)
    if not cv_import:
        return jsonify({'error': 'CV import not found.'}), 404
    if cv_import.status in ('applied', 'partially_applied'):
        return jsonify({'error': 'This import has already been applied.'}), 409
    body = request.get_json(silent=True) or {}
    decisions = body.get('decisions')
    if not isinstance(decisions, dict):
        return jsonify({'error': 'decisions must be an object keyed by review item id.'}), 400
    items = json_load(cv_import.review_items, [])
    known = {item['id'] for item in items}
    for item_id, decision in decisions.items():
        if item_id not in known:
            return jsonify({'error': f'Unknown review item: {item_id}'}), 400
        action = decision.get('action') if isinstance(decision, dict) else decision
        if action not in ('approve', 'skip', 'reject'):
            return jsonify({'error': 'Invalid review action.'}), 400
    for item in items:
        decision = decisions.get(item['id'])
        if decision:
            item['decision'] = decision.get('action') if isinstance(decision, dict) else decision
            if isinstance(decision, dict) and 'value' in decision:
                item['value'] = decision['value']
    cv_import.review_items = json.dumps(items, ensure_ascii=False)
    cv_import.reviewed_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'success': True, 'import': cv_import.to_dict()})


@cv_upload_bp.route('/cv/imports/<int:import_id>/apply', methods=['POST'])
@token_required
@role_required('job_seeker')
def apply_cv_import(current_user, import_id):
    """Apply only approved review items. No writes happen without explicit decisions."""
    cv_import = _own_import(current_user, import_id)
    if not cv_import:
        return jsonify({'error': 'CV import not found.'}), 404
    if cv_import.status in ('applied', 'partially_applied'):
        return jsonify({'error': 'This import has already been applied.'}), 409
    if not json_load(cv_import.review_items, []):
        return jsonify({
            'error': 'This CV import has no reviewable items to apply. Reject it and try a clearer CV, or edit your profile manually.'
        }), 400
    body = request.get_json(silent=True) or {}
    decisions = body.get('decisions') or {}
    if not decisions and not body.get('approve_all'):
        return jsonify({'error': 'Choose at least one item to approve, or confirm approve_all.'}), 400
    try:
        summary = _apply_cv_decisions(current_user, cv_import, body)
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return jsonify({'error': str(exc)}), 400
    except Exception as exc:
        db.session.rollback()
        logger.exception('CV apply failed')
        return jsonify({'error': 'Could not apply the selected changes.', 'details': str(exc)[:300]}), 500
    return jsonify({'success': True, 'summary': summary, 'import': cv_import.to_dict()})


@cv_upload_bp.route('/cv/imports/<int:import_id>/reject', methods=['POST'])
@token_required
@role_required('job_seeker')
def reject_cv_import(current_user, import_id):
    cv_import = _own_import(current_user, import_id)
    if not cv_import:
        return jsonify({'error': 'CV import not found.'}), 404
    if cv_import.status in ('applied', 'partially_applied'):
        return jsonify({'error': 'This import has already been applied and cannot be rejected.'}), 409
    cv_import.status = 'rejected'
    cv_import.reviewed_at = datetime.utcnow()
    db.session.commit()
    record_audit(current_user.id, 'cv.import_rejected', 'cv_import', cv_import.id, {})
    return jsonify({'success': True, 'import': cv_import.to_dict()})


@cv_upload_bp.route('/cv/imports/<int:import_id>/file', methods=['GET'])
@token_required
@role_required('job_seeker')
def download_cv_import(current_user, import_id):
    """The candidate can re-download only their own private upload."""
    cv_import = _own_import(current_user, import_id)
    if not cv_import or not cv_import.stored_path or not os.path.isfile(cv_import.stored_path):
        return jsonify({'error': 'CV file not found.'}), 404
    return send_file(cv_import.stored_path, mimetype=cv_import.mime_type or 'application/octet-stream',
                     as_attachment=True, download_name=cv_import.original_filename or 'cv')
