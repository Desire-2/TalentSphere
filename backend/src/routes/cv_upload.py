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

    formats = ('%Y-%m-%d', '%Y-%m', '%Y')
    for fmt in formats:
        try:
            parsed = datetime.strptime(value_str, fmt)
            if fmt == '%Y':
                return date(parsed.year, 1, 1)
            if fmt == '%Y-%m':
                return date(parsed.year, parsed.month, 1)
            return parsed.date()
        except ValueError:
            continue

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
    value_str = str(value)
    numbers = re.findall(r'\d+', value_str.replace(',', ''))
    if not numbers:
        return None
    try:
        return int(numbers[0])
    except ValueError:
        return None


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


def _parse_with_gemini(extracted_text: str, max_attempts: int = 2) -> Optional[Dict[str, Any]]:
    if genai is None:
        from src.services.resume_intelligence.parser import parse_resume_text
        content, metadata = parse_resume_text(extracted_text)
        return {**content, **metadata}
    api_key = os.getenv('GEMINI_API_KEY')
    if not api_key:
        from src.services.resume_intelligence.parser import parse_resume_text
        content, metadata = parse_resume_text(extracted_text)
        return {**content, **metadata}

    client = genai.Client(api_key=api_key)

    safe_text = _truncate_for_parse(extracted_text)
    model_candidates = [
        'gemini-2.5-flash-lite',
        'gemini-2.0-flash-exp',
        'gemini-1.5-flash',
    ]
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
    """Existing profile records grouped by section for duplicate detection."""
    return {
        'work_experience': [exp.to_dict() for exp in user.work_experiences.all()],
        'education': [edu.to_dict() for edu in user.educations.all()],
        'certifications': [cert.to_dict() for cert in user.certifications.all()],
        'projects': [project.to_dict() for project in user.projects.all()],
        'awards': [award.to_dict() for award in user.awards.all()],
        'languages': [language.to_dict() for language in user.languages.all()],
        'volunteer_experience': [exp.to_dict() for exp in user.volunteer_experiences.all()],
        'professional_memberships': [m.to_dict() for m in user.professional_memberships.all()],
    }


def _record_fields(section, existing):
    """Fields worth comparing when deciding whether an extracted record differs."""
    mapping = {
        'work_experience': ('start_date', 'end_date', 'description'),
        'education': ('start_date', 'end_date', 'gpa', 'degree_title'),
        'certifications': ('issue_date', 'expiry_date', 'credential_id'),
        'projects': ('description', 'start_date', 'end_date'),
        'awards': ('date_received', 'description'),
        'languages': ('proficiency_level',),
        'volunteer_experience': ('start_date', 'end_date', 'description'),
        'professional_memberships': ('membership_type', 'start_date'),
    }
    fields = mapping.get(section, ())
    return {field: existing.get(field) for field in fields}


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
    items = []
    profile = user.job_seeker_profile
    existing = _existing_records(user)

    for section, field, label, source in _SCALAR_SPECS:
        block = parsed_profile.get(section) or {}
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
        values = _to_list((parsed_profile.get(section) or {}).get(field))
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
                        not extracted_comparable[key] or str(extracted_comparable[key])[:10] == str(value)[:10]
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
            identity = _record_identity(item['section'], value if isinstance(value, dict) else {})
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
            existing[item['section']].append(record.to_dict())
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
    cv_import.status = 'applied' if not skipped and not rejected else (
        'partially_applied' if applied else 'rejected'
    )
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

        parsed_profile = _parse_with_gemini(extracted_text, max_attempts=2)
        if not parsed_profile:
            return jsonify({'error': 'Could not parse CV into valid profile JSON. Please review extracted text and try again.'}), 422

        return jsonify({
            'parsed_profile': parsed_profile,
            'confidence_note': 'Extracted from CV via Gemini AI',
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

        parsed = _parse_with_gemini(extracted_text, max_attempts=2)
        provider = 'gemini' if parsed else 'manual-entry-required'
        if not parsed:
            # Keep the document and extracted text so the candidate can enter
            # details manually instead of losing the upload.
            parsed = {}
        items = build_review_items(current_user, parsed)
        cv_import.extracted_text = extracted_text[:100000]
        cv_import.parsed_profile = json.dumps(parsed, ensure_ascii=False)
        cv_import.review_items = json.dumps(items, ensure_ascii=False)
        cv_import.provenance = json.dumps({
            'parser': provider,
            'model': os.getenv('GEMINI_MODEL', 'gemini-2.5-flash') if parsed else None,
            'confidence': 'derived-from-extracted-text',
            'verified': False,
            'extracted_at': datetime.utcnow().isoformat(),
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
