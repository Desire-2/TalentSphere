"""Deterministic resume parsing, CV content normalisation and layout diagnostics.

No AI is required: parsing is heading/pattern based and always reports a
confidence score plus the fields that need human review. The structured content
uses the same shape as Career Studio's renderer so the shared
``CareerDocumentRenderer`` can export PDF, DOCX and TXT without changes.
"""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
import uuid
import zipfile

from src.config.resume_intelligence import RI_SECTION_DEFAULT_TITLES
from src.services.career_agent.document_extraction import (
    CareerDocumentExtractionError,
    CareerExtractionService,
    UnsupportedCareerDocument,
)

from .taxonomy import HARD_SKILL_INDEX, SOFT_SKILL_INDEX, canonical_variants, HARD_SKILLS, SOFT_SKILLS
from .text import (
    bullet_key,
    bullets_are_duplicates,
    canonical_section_title,
    canonical_section_type,
    clean_inline,
    entries_are_duplicates,
    extract_email,
    extract_links,
    extract_location,
    extract_phone,
    looks_like_location,
    looks_like_location_fragment,
    normalize_phrase,
    parse_date_ranges,
    split_dates_meta,
    split_location_meta,
    split_text_fragments,
    strip_dangling_month,
    word_count,
)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


class ResumeParseError(RuntimeError):
    """Raised when an uploaded file cannot be parsed into a usable resume."""

    def __init__(self, message: str, *, code: str = "PARSE_FAILED", details: Optional[dict] = None):
        super().__init__(message)
        self.code = code
        self.details = details or {}


# ---------------------------------------------------------------------------
# Heading map for resume parsing
# ---------------------------------------------------------------------------
_HEADING_TYPES: Dict[str, Tuple[str, ...]] = {
    "summary": ("summary", "professional summary", "profile", "professional profile", "about", "about me",
                "career objective", "objective", "personal statement", "executive summary", "professional overview"),
    "experience": ("experience", "work experience", "professional experience", "employment", "employment history",
                   "work history", "career history", "relevant experience", "professional background",
                   "teaching experience", "facilitation experience", "teaching and facilitation experience",
                   "community and field experience", "field experience", "internship experience", "internships"),
    "education": ("education", "academic background", "academic history", "educational background",
                  "qualifications", "academic qualifications", "education and training"),
    "technical_skills": ("technical skills", "skills & tools", "skills and tools", "technologies", "technical proficiencies"),
    "soft_skills": ("soft skills", "interpersonal skills", "personal skills"),
    "skills": ("skills", "core skills", "core competencies", "key skills", "competencies", "skill set", "expertise"),
    "projects": ("projects", "personal projects", "selected projects", "key projects", "side projects", "portfolio"),
    "certifications": ("certifications", "certificates", "certification", "licenses", "licenses & certifications",
                       "certifications & licenses", "certifications and licenses", "training",
                       "training and certifications", "courses"),
    "languages": ("languages", "language skills"),
    "volunteer": ("volunteer", "volunteering", "volunteer experience", "community involvement", "community service",
                  "community engagement", "community engagement and volunteer experience"),
    "publications": ("publications", "papers", "research", "research experience"),
    "memberships": ("memberships", "professional memberships", "affiliations", "professional affiliations", "associations"),
    "awards": ("awards", "honors", "honours", "awards & honors", "achievements", "accomplishments", "awards and honors"),
    "additional": ("additional information", "additional", "interests", "hobbies", "references", "other", "other information"),
}
_HEADING_LOOKUP: Dict[str, str] = {}
for _sec_type, _aliases in _HEADING_TYPES.items():
    for _alias in _aliases:
        _HEADING_LOOKUP[normalize_phrase(_alias)] = _sec_type


def _heading_type_for_line(line: str) -> Optional[str]:
    stripped = line.strip()
    if not stripped or len(stripped) > 70:
        return None
    cleaned = stripped.strip(" #*-•·:|–—_").strip()
    cleaned = re.sub(r"\s*\((?:continued|cont\.?|cont'd)\)\s*$", "", cleaned, flags=re.I)
    norm = normalize_phrase(cleaned)
    if norm in _HEADING_LOOKUP:
        # Single generic words like "other" / "research" / "training" should look like a heading.
        if cleaned.lower() in {"other", "additional", "research", "training", "portfolio", "about", "profile"}:
            if not (stripped.isupper() or stripped.endswith(":") or stripped.endswith(" :")):
                return None
        return _HEADING_LOOKUP[norm]
    # Uppercase plural variants ("WORK EXPERIENCES")
    if norm.endswith("s") and norm[:-1] in _HEADING_LOOKUP and (stripped.isupper() or stripped.endswith(":")):
        return _HEADING_LOOKUP[norm[:-1]]
    return None


# ---------------------------------------------------------------------------
# Content shape helpers
# ---------------------------------------------------------------------------
def empty_resume_content() -> dict:
    return {
        "header": {
            "name": "",
            "professional_title": "",
            "email": "",
            "phone": "",
            "location": "",
            "links": [],
        },
        "sections": [],
    }


def _clean_header(raw: Any) -> dict:
    header = empty_resume_content()["header"]
    if not isinstance(raw, dict):
        return header
    for key in ("name", "professional_title", "email", "phone", "location"):
        header[key] = clean_inline(raw.get(key), max_length=180)
    links = raw.get("links")
    if isinstance(links, list):
        cleaned = []
        for link in links[:8]:
            value = clean_inline(link, max_length=300)
            if value:
                cleaned.append(value)
        header["links"] = cleaned
    return header


def _normalize_bullet(raw: Any) -> Optional[dict]:
    if isinstance(raw, str):
        text = clean_inline(raw, max_length=1500)
    elif isinstance(raw, dict):
        text = clean_inline(raw.get("text"), max_length=1500)
    else:
        return None
    if not text:
        return None
    bullet = {"id": new_id("b"), "text": text}
    if isinstance(raw, dict):
        if raw.get("id"):
            bullet["id"] = clean_inline(raw.get("id"), max_length=80)
        if isinstance(raw.get("placeholders"), list):
            bullet["placeholders"] = [
                clean_inline(item, max_length=300)
                for item in raw["placeholders"][:8]
                if clean_inline(item)
            ]
    return bullet


def _dedupe_bullets(bullets: List[dict]) -> List[dict]:
    result: List[dict] = []
    for bullet in bullets:
        if not isinstance(bullet, dict):
            continue
        text = clean_inline(bullet.get("text"), max_length=1500)
        if not text:
            continue
        match_index = next(
            (index for index, existing in enumerate(result) if bullets_are_duplicates(existing.get("text"), text)),
            None,
        )
        if match_index is None:
            item = dict(bullet)
            item["text"] = text
            result.append(item)
            continue
        existing = result[match_index]
        # Keep the fuller version of the same bullet.
        if len(bullet_key(text)) > len(bullet_key(existing.get("text") or "")):
            existing["text"] = text
    return result


def _merge_entries(primary: dict, other: dict) -> dict:
    merged = dict(primary)
    for field in ("heading", "subheading", "dates", "location"):
        left = merged.get(field) or ""
        right = other.get(field) or ""
        if not left and right:
            merged[field] = right
        elif right and len(right) > len(left):
            left_norm = normalize_phrase(left)
            right_norm = normalize_phrase(right)
            if left_norm and (left_norm in right_norm or right_norm in left_norm):
                merged[field] = right
    left_text = merged.get("text") or ""
    right_text = other.get("text") or ""
    if not left_text and right_text:
        merged["text"] = right_text
    elif right_text and right_text != left_text:
        left_norm = normalize_phrase(left_text)
        right_norm = normalize_phrase(right_text)
        if not left_norm or left_norm in right_norm:
            merged["text"] = right_text
        elif right_norm in left_norm:
            pass
        elif len(right_text) > len(left_text):
            merged["text"] = right_text
    bullets = list(merged.get("bullets") or [])
    bullets.extend(other.get("bullets") or [])
    merged["bullets"] = _dedupe_bullets(bullets)
    placeholders = list(merged.get("placeholders") or [])
    for item in other.get("placeholders") or []:
        if item not in placeholders:
            placeholders.append(item)
    if placeholders:
        merged["placeholders"] = placeholders[:8]
    return merged


def _dedupe_entries(entries: List[dict]) -> List[dict]:
    result: List[dict] = []
    for entry in entries:
        match_index = None
        for index, existing in enumerate(result):
            if entries_are_duplicates(existing, entry):
                match_index = index
                break
        if match_index is None:
            result.append(entry)
        else:
            result[match_index] = _merge_entries(result[match_index], entry)
    return result


def _looks_like_location(value: str) -> bool:
    return looks_like_location(value)


def _split_primary_field(heading: str, subheading: str) -> Tuple[str, str]:
    if heading and not subheading and (
        "|" in heading or re.search(r"\s+(?:at|@)\s+|\s+[–—-]\s+", heading)
    ):
        left, right = _split_heading_company(heading)
        if left and right and len(left) <= 140 and len(right) <= 200:
            return clean_inline(left, max_length=300), clean_inline(right, max_length=300)
    return heading, subheading


def _remove_date_ranges(value: str) -> str:
    ranges = parse_date_ranges(value)
    if not ranges:
        return clean_inline(value)
    result = value
    for item in reversed(ranges):
        start, end = item["span"]
        result = result[:start] + " " + result[end:]
    return clean_inline(result.strip(" ·|,;:-–—"))


def _extract_dates_from_field(value: str) -> Tuple[str, str]:
    ranges = parse_date_ranges(value)
    if not ranges:
        return value, ""
    remaining = _remove_date_ranges(value)
    if not remaining:
        return value, ""
    primary, _ = split_dates_meta(value)
    return remaining, primary


def normalize_entry(raw: Any) -> Optional[dict]:
    if isinstance(raw, str):
        raw = {"text": raw}
    if not isinstance(raw, dict):
        return None
    extra_bullets: List[str] = []

    def take_field(key: str, limit: int) -> str:
        fragments = split_text_fragments(raw.get(key), split_newlines=False)
        if not fragments:
            return ""
        for fragment in fragments[1:]:
            if len(fragment) > 1:
                extra_bullets.append(fragment)
        return clean_inline(fragments[0], max_length=limit)

    heading = take_field("heading", 300)
    subheading = strip_dangling_month(take_field("subheading", 300))
    dates_raw = take_field("dates", 400)
    location = take_field("location", 160)

    dates, date_meta = split_dates_meta(dates_raw)
    if date_meta:
        if not subheading:
            if _looks_like_location(date_meta):
                location = location or clean_inline(date_meta, max_length=160)
            else:
                subheading = clean_inline(date_meta, max_length=300)
        elif normalize_phrase(date_meta) not in normalize_phrase(subheading):
            if _looks_like_location(date_meta):
                if not location:
                    location = clean_inline(date_meta, max_length=160)
                elif normalize_phrase(date_meta) not in normalize_phrase(location):
                    location = clean_inline(f"{location} · {date_meta}", max_length=160)
            elif normalize_phrase(subheading) not in normalize_phrase(date_meta):
                subheading = clean_inline(f"{subheading} · {date_meta}", max_length=300)

    if not dates:
        for field in ("heading", "subheading"):
            current = heading if field == "heading" else subheading
            extracted, remaining = _extract_dates_from_field(current)
            if extracted:
                dates = clean_inline(extracted, max_length=120)
                if field == "heading":
                    heading = clean_inline(remaining, max_length=300)
                else:
                    subheading = clean_inline(remaining, max_length=300)
                break

    heading, subheading = _split_primary_field(heading, subheading)
    if subheading:
        primary_subheading, subheading_location = split_location_meta(subheading)
        if subheading_location and not location:
            location = clean_inline(subheading_location, max_length=160)
        if subheading_location:
            subheading = primary_subheading

    raw_text = raw.get("text")
    text_val = ""
    if raw_text is not None:
        raw_text_str = str(raw_text)
        leading_marker = bool(re.match(
            r"^\s*(?:\(?\s*cid\s*:\s*\d+\s*\)?|[•●▪◦‣∙✓✔☑✅])", raw_text_str, re.I
        ))
        fragments = split_text_fragments(raw_text_str, split_newlines=False)
        if leading_marker or len(fragments) > 1:
            extra_bullets.extend(fragments)
        elif fragments:
            text_val = clean_inline(fragments[0], max_length=4000)

    bullets: List[dict] = []
    raw_bullets = raw.get("bullets")
    raw_items: List[Any] = []
    if isinstance(raw_bullets, list):
        raw_items = raw_bullets[:60]
    elif isinstance(raw_bullets, str):
        raw_items = [raw_bullets]
    for item in raw_items:
        if isinstance(item, dict):
            fragments = split_text_fragments(item.get("text"))
            for fragment in fragments:
                if looks_like_location_fragment(fragment):
                    if not location:
                        location = clean_inline(fragment, max_length=160)
                    continue
                bullet = _normalize_bullet({**item, "text": fragment})
                if bullet:
                    bullets.append(bullet)
        else:
            for fragment in split_text_fragments(item):
                if looks_like_location_fragment(fragment):
                    if not location:
                        location = clean_inline(fragment, max_length=160)
                    continue
                bullet = _normalize_bullet(fragment)
                if bullet:
                    bullets.append(bullet)
    for fragment in extra_bullets:
        for piece in split_text_fragments(fragment):
            if looks_like_location_fragment(piece):
                if not location:
                    location = clean_inline(piece, max_length=160)
                continue
            bullet = _normalize_bullet(piece)
            if bullet:
                bullets.append(bullet)
    bullets = _dedupe_bullets(bullets)

    if not any([heading, subheading, dates, location, text_val, bullets]):
        return None
    entry = {
        "id": clean_inline(raw.get("id"), max_length=80) or new_id("e"),
        "heading": heading,
        "subheading": subheading,
        "dates": dates,
        "location": location,
        "text": text_val,
        "bullets": bullets,
    }
    if isinstance(raw.get("placeholders"), list):
        entry["placeholders"] = [
            clean_inline(item, max_length=300)
            for item in raw["placeholders"][:8]
            if clean_inline(item)
        ]
    return entry


def normalize_section(raw: Any) -> Optional[dict]:
    if not isinstance(raw, dict):
        return None
    sec_type = canonical_section_type(raw.get("type"), raw.get("title"), allow_custom=True)
    title = canonical_section_title(sec_type, raw.get("title"))
    entries: List[dict] = []
    if isinstance(raw.get("entries"), list):
        for item in raw["entries"][:40]:
            entry = normalize_entry(item)
            if entry:
                entries.append(entry)
    # A section with neither entries nor text is allowed only if it was
    # explicitly created with a title (skeleton section); normalise text into
    # an entry so the renderer never loses content.
    if not entries and raw.get("text"):
        entry = normalize_entry({"id": new_id("e"), "text": raw.get("text")})
        if entry:
            entries.append(entry)
    entries = _dedupe_entries(entries)
    return {
        "id": clean_inline(raw.get("id"), max_length=80) or new_id("s"),
        "type": sec_type,
        "title": title,
        "entries": entries,
    }


def _section_merge_key(section: dict) -> Tuple[str, str]:
    if section.get("type") == "custom":
        return "custom", normalize_phrase(section.get("title") or "")
    return str(section.get("type") or ""), ""


def _prefers_volunteer_section(entry: dict) -> bool:
    heading = normalize_phrase(entry.get("heading") or "")
    return any(word in heading for word in ("volunteer", "commission", "community service"))


def _dedupe_experience_volunteer(sections: List[dict]) -> List[dict]:
    """Merge the same role repeated in work experience and volunteering.

    Teaching/facilitation/community/field sections collapse into ``experience``
    while community-volunteer sections collapse into ``volunteer``. A role
    copied into both canonical sections is kept once: volunteer-flavoured
    titles stay under volunteering, everything else stays under experience.
    """
    experience = next((s for s in sections if s.get("type") == "experience"), None)
    volunteer = next((s for s in sections if s.get("type") == "volunteer"), None)
    if not experience or not volunteer:
        return sections
    kept_experience: List[dict] = []
    volunteer_entries = list(volunteer.get("entries") or [])
    for entry in experience.get("entries") or []:
        match_index = next(
            (i for i, existing in enumerate(volunteer_entries) if entries_are_duplicates(existing, entry)),
            None,
        )
        if match_index is None:
            kept_experience.append(entry)
        elif _prefers_volunteer_section(entry):
            volunteer_entries[match_index] = _merge_entries(volunteer_entries[match_index], entry)
        else:
            removed = volunteer_entries.pop(match_index)
            kept_experience.append(_merge_entries(entry, removed))
    experience["entries"] = kept_experience
    volunteer["entries"] = volunteer_entries
    if not volunteer_entries:
        sections = [section for section in sections if section is not volunteer]
    return sections


def normalize_resume_content(raw: Any) -> dict:
    """Coerce arbitrary input into the bounded, de-duplicated CV content shape."""
    content = empty_resume_content()
    if not isinstance(raw, dict):
        return content
    content["header"] = _clean_header(raw.get("header"))
    sections: List[dict] = []
    raw_sections = raw.get("sections")
    if isinstance(raw_sections, list):
        for item in raw_sections[:30]:
            section = normalize_section(item)
            if not section:
                continue
            key = _section_merge_key(section)
            existing = next((s for s in sections if _section_merge_key(s) == key), None)
            if existing is None:
                sections.append(section)
            else:
                existing["entries"] = _dedupe_entries(existing["entries"] + section["entries"])
    content["sections"] = _dedupe_experience_volunteer(sections)
    if raw.get("document_type"):
        content["document_type"] = "CV"
    return content


def normalize_cover_letter_content(raw: Any) -> dict:
    content = {
        "document_type": "COVER_LETTER",
        "header": _clean_header((raw or {}).get("header") if isinstance(raw, dict) else {}),
        "recipient": {"company": "", "role": "", "address": "", "salutation": "Dear Hiring Manager,"},
        "subject": "",
        "body": {"paragraphs": [], "closing": "Sincerely,"},
    }
    if not isinstance(raw, dict):
        return content
    recipient = raw.get("recipient") if isinstance(raw.get("recipient"), dict) else {}
    content["recipient"] = {
        "company": clean_inline(recipient.get("company"), max_length=200),
        "role": clean_inline(recipient.get("role"), max_length=200),
        "address": clean_inline(recipient.get("address"), max_length=300),
        "salutation": clean_inline(recipient.get("salutation") or "Dear Hiring Manager,", max_length=160),
    }
    content["subject"] = clean_inline(raw.get("subject"), max_length=300)
    body = raw.get("body") if isinstance(raw.get("body"), dict) else {}
    paragraphs: List[dict] = []
    raw_paragraphs = body.get("paragraphs")
    if isinstance(raw_paragraphs, list):
        for item in raw_paragraphs[:12]:
            if isinstance(item, str):
                text = clean_inline(item, max_length=4000)
                p_id = new_id("p")
            elif isinstance(item, dict):
                text = clean_inline(item.get("text"), max_length=4000)
                p_id = clean_inline(item.get("id"), max_length=80) or new_id("p")
            else:
                continue
            if text:
                paragraphs.append({"id": p_id, "text": text})
    if not paragraphs and isinstance(body.get("text"), str) and body["text"].strip():
        for chunk in re.split(r"\n\s*\n", body["text"].strip()):
            cleaned = clean_inline(chunk, max_length=4000)
            if cleaned:
                paragraphs.append({"id": new_id("p"), "text": cleaned})
    content["body"] = {
        "paragraphs": paragraphs,
        "closing": clean_inline(body.get("closing") or "Sincerely,", max_length=120),
    }
    return content


def normalize_content(document_type: str, raw: Any) -> dict:
    if str(document_type or "").upper() == "COVER_LETTER":
        return normalize_cover_letter_content(raw)
    return normalize_resume_content(raw)


def _entry_plain_lines(entry: dict) -> List[str]:
    lines: List[str] = []
    left = " | ".join(part for part in (entry.get("heading"), entry.get("subheading")) if part)
    meta = " · ".join(part for part in (entry.get("dates"), entry.get("location")) if part)
    if left:
        lines.append(left)
    if meta:
        lines.append(meta)
    if entry.get("text"):
        lines.append(entry["text"])
    for bullet in entry.get("bullets", []) or []:
        if bullet.get("text"):
            lines.append(f"• {bullet['text']}")
    return lines


def content_to_plain_text(document_type: str, content: Any) -> str:
    """Deterministic plain text used for scoring and exports (mirrors renderer)."""
    content = content or {}
    header = content.get("header") or {}
    header_lines = [
        header.get("name") or "",
        header.get("professional_title") or "",
        " | ".join(part for part in (header.get("email") or "", header.get("phone") or "", header.get("location") or "") if part),
        " | ".join(link for link in (header.get("links") or []) if link),
    ]
    lines: List[str] = [line for line in header_lines if line]
    if str(document_type or "").upper() == "COVER_LETTER":
        recipient = content.get("recipient") or {}
        recipient_lines = [recipient.get(key) for key in ("company", "role", "address") if recipient.get(key)]
        if recipient_lines:
            lines.extend([""] + recipient_lines)
        if content.get("subject"):
            lines.extend(["", f"Re: {content['subject']}"])
        if recipient.get("salutation"):
            lines.extend(["", recipient["salutation"]])
        body = content.get("body") or {}
        paragraphs = body.get("paragraphs") or []
        for paragraph in paragraphs:
            text = paragraph.get("text") if isinstance(paragraph, dict) else str(paragraph)
            if text:
                lines.extend(["", text])
        lines.extend(["", body.get("closing") or "Sincerely,", header.get("name") or ""])
        return "\n".join(lines).strip() + "\n"
    for section in content.get("sections") or []:
        entries = section.get("entries") or []
        if not entries:
            continue
        lines.extend(["", str(section.get("title") or "").upper()])
        for entry in entries:
            lines.extend(_entry_plain_lines(entry))
    return "\n".join(lines).strip() + "\n"


def resume_plain_text_for_scoring(content: Any) -> str:
    """Plain text with heading + metadata preserved for scoring/profile extraction.

    The public renderer-style plain text puts entry heading and subheading on
    one line separated by ``|``; scoring can still find titles and dates there.
    We keep the same output so tests and exports agree.
    """
    return content_to_plain_text("RESUME", content)


# ---------------------------------------------------------------------------
# Resume parsing
# ---------------------------------------------------------------------------
_BULLET_RE = re.compile(r"^\s*(?:[•●▪◦‣∙·*\-–—]|\d{1,2}[.)])\s+")
_DATE_RANGE_RE = re.compile(
    r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*[,.]?\s*)?(?:19|20)\d{2}"
    r"(?:\s*[-–—]\s*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*[,.]?\s*)?(?:(?:19|20)\d{2}|present|current|now|ongoing))?",
    re.I,
)
_SEP_RE = re.compile(r"\s+(?:at|@)\s+|\s+[|–—]\s+|\s+-\s+")
_LOCATION_HINT_RE = re.compile(r",\s*([A-Z][A-Za-z .'-]+(?:,\s*[A-Z][A-Za-z .'-]+)?)$")


def _split_heading_company(text: str) -> Tuple[str, str]:
    text = text.strip(" -–—•\t")
    match = _SEP_RE.search(text)
    if match:
        left = text[: match.start()].strip(" -–—|")
        right = text[match.end():].strip(" -–—|")
        if left and right and len(left) <= 90 and len(right) <= 90:
            return left, right
    return text, ""


def _looks_like_name(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 60 or "@" in stripped or "http" in stripped.lower():
        return False
    if _heading_type_for_line(stripped):
        return False
    if re.search(r"\d", stripped):
        return False
    words = stripped.split()
    if not (1 <= len(words) <= 5):
        return False
    # Reject lines that are clearly titles rather than names.
    title_words = {"engineer", "developer", "manager", "analyst", "designer", "specialist", "consultant",
                   "scientist", "officer", "director", "assistant", "associate", "coordinator", "accountant",
                   "teacher", "nurse", "resume", "curriculum", "vitae", "cv"}
    if any(word.lower().strip(".,") in title_words for word in words):
        return False
    letters = sum(1 for ch in stripped if ch.isalpha())
    return letters >= max(2, len(stripped) * 0.6)


def _looks_like_title_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped or "@" in stripped or "http" in stripped.lower() or len(stripped) > 90:
        return False
    if _heading_type_for_line(stripped):
        return False
    if re.search(r"\b(?:19|20)\d{2}\b", stripped):
        return False
    words = stripped.split()
    if not (1 <= len(words) <= 10):
        return False
    title_words = {"engineer", "developer", "manager", "analyst", "designer", "specialist", "consultant",
                   "scientist", "officer", "director", "assistant", "associate", "coordinator", "accountant",
                   "teacher", "nurse", "administrator", "architect", "technician", "supervisor", "lead",
                   "executive", "representative", "strategist", "writer", "recruiter", "pharmacist", "doctor",
                   "professor", "lecturer", "trainer", "controller", "auditor", "owner", "programmer", "tester"}
    if any(word.lower().strip(".,") in title_words for word in words):
        return True
    # A concise capitalized line directly under the name that is not contact info.
    return False


def _skill_section_type(lines: Sequence[str], heading_type: str) -> str:
    if heading_type in ("technical_skills", "soft_skills"):
        return heading_type
    soft_hits = 0
    hard_hits = 0
    for line in lines:
        norm = normalize_phrase(line)
        for alias in SOFT_SKILL_INDEX:
            if alias and re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", norm):
                soft_hits += 1
                break
        for alias in HARD_SKILL_INDEX:
            if alias and re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", norm):
                hard_hits += 1
                break
    if soft_hits and soft_hits > hard_hits:
        return "soft_skills"
    return "skills"


def _skill_entries(lines: Sequence[str], sec_type: str) -> List[dict]:
    entries: List[dict] = []
    for line in lines:
        text = _BULLET_RE.sub("", line).strip()
        if not text:
            continue
        # "Languages: Python, SQL" -> heading + text
        labeled = re.match(r"^([A-Za-z][A-Za-z0-9 &/+.#-]{1,40})\s*:\s*(.+)$", text)
        if labeled:
            entries.append({
                "id": new_id("e"), "heading": clean_inline(labeled.group(1), max_length=80),
                "subheading": "", "dates": "", "location": "",
                "text": clean_inline(labeled.group(2), max_length=1200), "bullets": [],
            })
        else:
            entries.append({
                "id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "",
                "text": clean_inline(text, max_length=1200), "bullets": [],
            })
    if not entries:
        return []
    # Merge consecutive unnamed entries into one comma-block entry for readability.
    merged: List[dict] = []
    buffer: List[str] = []
    for entry in entries:
        if entry["heading"]:
            if buffer:
                merged.append({"id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "", "text": ", ".join(buffer), "bullets": []})
                buffer = []
            merged.append(entry)
        else:
            buffer.append(entry["text"])
    if buffer:
        merged.append({"id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "", "text": ", ".join(buffer), "bullets": []})
    return [{**entry, "text": clean_inline(entry["text"], max_length=3000)} for entry in merged[:20]]


def _split_section_lines(lines: Sequence[str]) -> List[List[str]]:
    """Split a section body into entries.

    A new entry starts at a blank line, at a second dated line, at a new
    heading-like line after the current entry already has a date, or at a
    dated line that carries its own heading text.
    """
    entries: List[List[str]] = []
    current: List[str] = []

    def current_has_date() -> bool:
        return any(re.search(r"\b(?:19|20)\d{2}\b", item) for item in current)

    def flush() -> None:
        nonlocal current
        if current:
            entries.append(current)
            current = []

    for raw in lines:
        line = raw.strip()
        if not line:
            flush()
            continue
        is_bullet = bool(_BULLET_RE.match(line))
        has_date = bool(re.search(r"\b(?:19|20)\d{2}\b", line))
        if is_bullet:
            current.append(line)
            continue
        if not current:
            current.append(line)
            continue
        if has_date and not current_has_date():
            # Date line belonging to the current entry (e.g. "2021 - Present").
            current.append(line)
            continue
        if has_date and current_has_date():
            # A second dated line starts the next entry (possibly a one-line
            # entry like "Developer, Acme | 2019 - 2021").
            flush()
            current.append(line)
            continue
        # No date: a second/third header-like line after the entry already has
        # a date begins the next entry ("Junior Developer at Kivu Tech").
        if current_has_date() and not is_bullet:
            non_bullet_count = sum(1 for item in current if not _BULLET_RE.match(item))
            if len(line) <= 120 and non_bullet_count < 3:
                flush()
        current.append(line)
    flush()
    return entries


def _extract_dates(text: str) -> str:
    match = _DATE_RANGE_RE.search(text)
    if not match:
        return ""
    return clean_inline(match.group(0), max_length=80)


def _strip_dates(text: str) -> str:
    stripped = _DATE_RANGE_RE.sub(" ", text or "")
    # Removing a date can leave empty parentheses behind, e.g. "Role (Jan 2020 -
    # Present)" -> "Role ( )". Clean those artifacts up so headings stay tidy.
    stripped = re.sub(r"\(\s*\)", " ", stripped)
    stripped = re.sub(r"[ \t]{2,}", " ", stripped)
    return clean_inline(stripped.strip(" |–—-·,()"), max_length=300)


def _parse_experience_entry(lines: Sequence[str], section_type: str) -> dict:
    non_bullets = [line for line in lines if not _BULLET_RE.match(line)]
    bullets = [_BULLET_RE.sub("", line).strip() for line in lines if _BULLET_RE.match(line)]
    body = " ".join(non_bullets)
    dates = ""
    for line in non_bullets:
        found = _extract_dates(line)
        if found:
            dates = found
            break
    heading = ""
    subheading = ""
    location = ""
    remaining_non_bullets: List[str] = []
    header_lines_used = 0
    for line in non_bullets:
        line_date = _extract_dates(line)
        cleaned = _strip_dates(line)
        if header_lines_used == 0 and cleaned:
            # First header-like line: "Job Title | Company" or "Job Title at Company".
            heading, subheading = _split_heading_company(cleaned)
            header_lines_used = 1
            continue
        if line_date:
            # Date/meta line: keep date (already captured) and pull out a location if present.
            if cleaned and not location and len(cleaned) <= 80 and header_lines_used <= 2:
                if "|" in cleaned or "·" in cleaned:
                    parts = [part.strip() for part in re.split(r"[|·]", cleaned) if part.strip()]
                    location = parts[-1] if parts else cleaned
                elif "," in cleaned or _LOCATION_HINT_RE.search(cleaned):
                    location = cleaned
                header_lines_used = 2
            continue
        if header_lines_used == 1 and not subheading and cleaned and len(cleaned) <= 110:
            if "," in cleaned and _LOCATION_HINT_RE.search(cleaned):
                parts = cleaned.rsplit(",", 1)
                subheading, location = parts[0].strip(), parts[1].strip()
            else:
                subheading = cleaned
            header_lines_used = 2
            continue
        if header_lines_used == 1 and cleaned and len(cleaned) <= 110 and not heading:
            heading = cleaned
            header_lines_used = 2
            continue
        remaining_non_bullets.append(line)

    # Remaining lines: long ones become achievement bullets, short ones are
    # kept as bullets too so no content from the original resume is lost.
    for line in remaining_non_bullets:
        cleaned = _strip_dates(line)
        if not cleaned:
            continue
        if _BULLET_RE.match(line):
            bullets.append(_BULLET_RE.sub("", line).strip())
        else:
            bullets.append(cleaned)
    bullet_objs = [{"id": new_id("b"), "text": clean_inline(text, max_length=1500)} for text in bullets if text]
    return {
        "id": new_id("e"), "heading": clean_inline(heading, max_length=200),
        "subheading": clean_inline(subheading, max_length=200), "dates": dates,
        "location": clean_inline(location, max_length=120), "text": "", "bullets": bullet_objs[:20],
    }


def _parse_education_entry(lines: Sequence[str]) -> dict:
    non_bullets = [line for line in lines if not _BULLET_RE.match(line)]
    bullets = [_BULLET_RE.sub("", line).strip() for line in lines if _BULLET_RE.match(line)]
    dates = ""
    for line in non_bullets:
        found = _extract_dates(line)
        if found:
            dates = found
            break
    heading = ""
    subheading = ""
    location = ""
    extras: List[str] = []
    for index, line in enumerate(non_bullets):
        cleaned = _strip_dates(line)
        if not cleaned:
            continue
        if not heading:
            heading, subheading = _split_heading_company(cleaned)
        elif not subheading and len(cleaned) <= 120:
            if "," in cleaned and _LOCATION_HINT_RE.search(cleaned):
                parts = cleaned.rsplit(",", 1)
                subheading, location = parts[0].strip(), parts[1].strip()
            else:
                subheading = cleaned
        elif len(cleaned) > 60:
            bullets.append(cleaned)
        else:
            extras.append(cleaned)
    bullet_objs = [{"id": new_id("b"), "text": clean_inline(text, max_length=1500)} for text in bullets if text]
    return {
        "id": new_id("e"), "heading": clean_inline(heading, max_length=200),
        "subheading": clean_inline(subheading, max_length=200), "dates": dates,
        "location": clean_inline(location, max_length=120),
        "text": clean_inline(" · ".join(extras), max_length=1000), "bullets": bullet_objs[:12],
    }


def _parse_generic_entry(lines: Sequence[str], sec_type: str) -> dict:
    non_bullets = [line for line in lines if not _BULLET_RE.match(line)]
    bullets = [_BULLET_RE.sub("", line).strip() for line in lines if _BULLET_RE.match(line)]
    dates = ""
    for line in non_bullets:
        found = _extract_dates(line)
        if found:
            dates = found
            break
    heading = ""
    subheading = ""
    extras: List[str] = []
    for line in non_bullets:
        cleaned = _strip_dates(line)
        if not cleaned:
            continue
        if not heading:
            heading, subheading = _split_heading_company(cleaned)
        elif len(cleaned) > 110:
            bullets.append(cleaned)
        else:
            extras.append(cleaned)
    bullet_objs = [{"id": new_id("b"), "text": clean_inline(text, max_length=1500)} for text in bullets if text]
    return {
        "id": new_id("e"), "heading": clean_inline(heading, max_length=200),
        "subheading": clean_inline(subheading, max_length=200), "dates": dates, "location": "",
        "text": clean_inline(" · ".join(extras), max_length=1200), "bullets": bullet_objs[:12],
    }


def parse_resume_text(text: str) -> Tuple[dict, dict]:
    """Parse plain resume text into structured CV content + confidence metadata."""
    raw_text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = raw_text.split("\n")
    content = empty_resume_content()
    header = content["header"]

    email = extract_email(raw_text)
    phone = extract_phone(raw_text)
    location = extract_location(raw_text)
    links = extract_links(raw_text)
    header["email"] = email or ""
    header["phone"] = phone or ""
    header["location"] = location or ""
    header["links"] = links

    # Locate the first heading so the preamble can be treated as the header.
    heading_positions: List[Tuple[int, str]] = []
    for index, line in enumerate(lines):
        sec = _heading_type_for_line(line)
        if sec:
            heading_positions.append((index, sec))
    first_heading_index = heading_positions[0][0] if heading_positions else len(lines)
    preamble = [line.strip() for line in lines[:first_heading_index] if line.strip()]

    def _location_from_contact_line(line: str) -> str:
        """Recover a location from a contact line like 'a@b.com | +250… | Kigali, Rwanda'."""
        for segment in re.split(r"\s*[|·]\s*|\s+—\s+|\s+-\s+", line):
            segment = segment.strip(" ,")
            if not segment or len(segment) > 80:
                continue
            if "@" in segment or re.search(r"\+?\d[\d\s().-]{6,}", segment):
                continue
            if re.search(r"(?:19|20)\d{2}", segment):
                continue
            if not re.search(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b", segment):
                continue
            if "," in segment or re.search(
                r"remote|rwanda|kenya|uganda|tanzania|nigeria|ghana|ethiopia|united|canada|india|germany|france|uk|usa",
                segment,
                re.I,
            ):
                return clean_inline(segment, max_length=160)
        return ""

    # Name & title from preamble.
    name = ""
    professional_title = ""
    contact_lines: List[str] = []
    for line in preamble:
        stripped = line.strip(" |·,")
        if not stripped:
            continue
        if "@" in stripped or re.search(r"https?://|www\.|linkedin\.com|github\.com", stripped, re.I):
            contact_lines.append(stripped)
            if not header["location"]:
                header["location"] = _location_from_contact_line(stripped)
            # Could also contain name on same line? Keep simple; strip contact tokens.
            continue
        if re.search(r"\+?\d[\d\s().-]{7,}", stripped) and len(stripped) < 40:
            contact_lines.append(stripped)
            if not header["location"]:
                header["location"] = _location_from_contact_line(stripped)
            continue
        if not name:
            candidate_name = re.sub(r"^(?:curriculum vitae|resume|cv)\s*[-–—:]*\s*", "", stripped, flags=re.I).strip()
            if candidate_name and _looks_like_name(candidate_name):
                name = candidate_name
                continue
        if not professional_title and _looks_like_title_line(stripped):
            professional_title = stripped.strip(" -–—|")
            continue
        # A preamble line that looks like location/contact info
        if len(stripped) <= 80:
            if not location and re.search(r"\b[A-Z][a-z]+(?:,\s*[A-Z][a-z]+)?\b", stripped) and not re.search(r"(?:19|20)\d{2}", stripped):
                # Only treat as location when the line has a comma or a known country/remote word.
                if "," in stripped or re.search(r"remote|rwanda|kenya|uganda|nigeria|ghana|united|canada|india|germany|france|uk|usa", stripped, re.I):
                    header["location"] = header["location"] or stripped
            continue
    if not name and preamble:
        name = preamble[0].strip(" -–—|")
    header["name"] = clean_inline(name, max_length=120)
    header["professional_title"] = clean_inline(professional_title, max_length=140)

    # Group lines per heading.
    buckets: List[Tuple[str, List[str]]] = []
    current_type: Optional[str] = None
    current_lines: List[str] = []
    for index, line in enumerate(lines):
        if index < first_heading_index:
            continue
        sec_type = _heading_type_for_line(line)
        if sec_type:
            if current_type is not None:
                buckets.append((current_type, current_lines))
            current_type = sec_type
            current_lines = []
        elif current_type is not None:
            current_lines.append(line)
    if current_type is not None:
        buckets.append((current_type, current_lines))

    # Merge consecutive same-type headings.
    merged_buckets: List[Tuple[str, List[str]]] = []
    for sec_type, sec_lines in buckets:
        if merged_buckets and merged_buckets[-1][0] == sec_type:
            merged_buckets[-1] = (sec_type, merged_buckets[-1][1] + [""] + sec_lines)
        else:
            merged_buckets.append((sec_type, list(sec_lines)))

    found_sections: List[str] = []
    for sec_type, sec_lines in merged_buckets:
        non_empty = [line for line in sec_lines if line.strip()]
        if not non_empty:
            continue
        found_sections.append(sec_type)
        if sec_type == "summary":
            text_block = " ".join(line.strip() for line in non_empty)
            content["sections"].append({
                "id": new_id("s"), "type": "summary", "title": RI_SECTION_DEFAULT_TITLES["summary"],
                "entries": [{
                    "id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "",
                    "text": clean_inline(text_block, max_length=2500), "bullets": [],
                }],
            })
        elif sec_type in ("skills", "technical_skills", "soft_skills"):
            resolved_type = _skill_section_type(non_empty, sec_type)
            entries = _skill_entries(non_empty, resolved_type)
            if entries:
                content["sections"].append({
                    "id": new_id("s"), "type": resolved_type,
                    "title": RI_SECTION_DEFAULT_TITLES.get(resolved_type, "Skills"),
                    "entries": entries,
                })
        elif sec_type == "additional":
            text_block = "\n".join(line.strip() for line in non_empty)
            content["sections"].append({
                "id": new_id("s"), "type": "additional", "title": RI_SECTION_DEFAULT_TITLES["additional"],
                "entries": [{
                    "id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "",
                    "text": clean_inline(text_block, max_length=3000), "bullets": [],
                }],
            })
        else:
            entries: List[dict] = []
            for chunk in _split_section_lines(sec_lines):
                if sec_type == "experience":
                    entry = _parse_experience_entry(chunk, sec_type)
                elif sec_type == "education":
                    entry = _parse_education_entry(chunk)
                else:
                    entry = _parse_generic_entry(chunk, sec_type)
                if any(entry.get(key) for key in ("heading", "subheading", "dates", "text", "bullets")):
                    entries.append(entry)
            if entries:
                content["sections"].append({
                    "id": new_id("s"), "type": sec_type,
                    "title": RI_SECTION_DEFAULT_TITLES.get(sec_type, sec_type.title()),
                    "entries": entries[:20],
                })

    # Fallback: if no headings were found, keep the body as an "additional"
    # section so the user still sees and can correct their content.
    if not content["sections"] and raw_text.strip():
        body_lines = [line.strip() for line in lines if line.strip()]
        # Exclude the header lines from the fallback body when possible.
        body_text = "\n".join(body_lines[1:]) if len(body_lines) > 1 else "\n".join(body_lines)
        content["sections"].append({
            "id": new_id("s"), "type": "additional", "title": "Resume Content",
            "entries": [{
                "id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "",
                "text": clean_inline(body_text, max_length=6000), "bullets": [],
            }],
        })

    # Confidence model ------------------------------------------------------
    field_confidence: Dict[str, float] = {}
    field_confidence["name"] = 0.9 if name and header["name"] else 0.0
    field_confidence["professional_title"] = 0.82 if professional_title else 0.0
    field_confidence["email"] = 0.98 if email else 0.0
    field_confidence["phone"] = 0.8 if phone else 0.0
    field_confidence["location"] = 0.65 if header["location"] else 0.0
    field_confidence["links"] = 0.9 if links else 0.0

    section_map = {section["type"]: section for section in content["sections"]}
    has_experience = "experience" in section_map
    has_dates = bool(parse_date_ranges("\n".join(
        entry.get("dates", "") for entry in (section_map.get("experience", {}).get("entries") or [])
    )))
    experience_conf = 0.0
    if has_experience:
        experience_conf = 0.85 if has_dates else 0.55
    field_confidence["experience"] = experience_conf
    field_confidence["education"] = 0.82 if "education" in section_map else 0.0
    skills_present = any(key in section_map for key in ("skills", "technical_skills", "soft_skills"))
    field_confidence["skills"] = 0.8 if skills_present else 0.0
    field_confidence["summary"] = 0.7 if "summary" in section_map else 0.0
    field_confidence["projects"] = 0.75 if "projects" in section_map else 0.0
    field_confidence["certifications"] = 0.75 if "certifications" in section_map else 0.0

    weights = {
        "name": 0.12, "email": 0.12, "phone": 0.06, "location": 0.05, "professional_title": 0.08,
        "experience": 0.25, "education": 0.1, "skills": 0.16, "summary": 0.06,
    }
    # Only weighted core fields can force a review. Optional sections such as
    # links, projects or certifications are nice-to-have and must not flag an
    # otherwise complete resume as low-confidence.
    low_confidence_fields = sorted(
        [key for key, value in field_confidence.items() if key in weights and value and value < 0.65]
        + [f"missing:{key}" for key, value in field_confidence.items() if key in weights and value == 0.0]
    )
    confidence = round(sum(field_confidence.get(key, 0.0) * weight for key, weight in weights.items()) / sum(weights.values()) * 100.0, 1)
    # Penalise heavy fallback and empty text.
    if not found_sections:
        confidence = min(confidence, 40.0)
    if word_count(raw_text) < 80:
        confidence = min(confidence, 55.0)

    warnings: List[str] = []
    for field in ("name", "email", "phone", "location"):
        if not header[field]:
            warnings.append(f"No {field.replace('_', ' ')} was found; add it in the parsed-content review.")
    if not has_experience:
        warnings.append("No Work Experience section was detected. Use a standard heading such as 'Work Experience'.")
    elif not has_dates:
        warnings.append("Experience was found without readable dates; verify the date ranges.")
    if not skills_present:
        warnings.append("No Skills section was detected. Add one with the skills you can evidence.")
    if not any(key in section_map for key in ("education",)):
        warnings.append("No Education section was detected.")
    elif not has_experience:
        warnings.append("Review entry grouping in the parsed content; adjust anything that was split incorrectly.")

    metadata = {
        "parsed_by": "deterministic",
        "parser_version": "ts-ri-parser-1.0",
        "confidence": confidence,
        "field_confidence": {key: round(value, 2) for key, value in field_confidence.items()},
        "low_confidence_fields": low_confidence_fields,
        "requires_review": bool(confidence < 75 or low_confidence_fields),
        "warnings": warnings,
        "sections_found": found_sections,
        "word_count": word_count(raw_text),
        "reviewed": False,
        "reviewed_at": None,
    }
    return content, metadata


# ---------------------------------------------------------------------------
# File layout diagnostics (PDF / DOCX)
# ---------------------------------------------------------------------------
def _pdf_diagnostics(payload: bytes) -> dict:
    import pdfplumber

    diagnostics: Dict[str, Any] = {
        "file_type": "pdf",
        "pages": 0,
        "tables": 0,
        "images": 0,
        "fonts": [],
        "font_sizes_pt": [],
        "multi_column": False,
        "header_footer_contact": False,
        "text_boxes": False,
    }
    fonts: Dict[str, int] = {}
    sizes: Dict[float, int] = {}
    multi_column_pages = 0
    content_pages = 0
    gap_lines_total = 0
    lines_total = 0
    with pdfplumber.open(BytesIO(payload)) as pdf:
        diagnostics["pages"] = len(pdf.pages)
        for page in pdf.pages[:6]:
            try:
                diagnostics["tables"] += len(page.find_tables() or [])
            except Exception:
                pass
            try:
                diagnostics["images"] += len(page.images or [])
            except Exception:
                pass
            try:
                chars = page.chars or []
                for char in chars:
                    font = char.get("fontname")
                    if font:
                        fonts[font] = fonts.get(font, 0) + 1
                    size = char.get("size")
                    if size:
                        rounded = round(float(size), 1)
                        sizes[rounded] = sizes.get(rounded, 0) + 1
            except Exception:
                pass
            # Multi-column heuristic: lines with a wide horizontal gap that
            # contain words on both sides across several lines.
            try:
                words = page.extract_words() or []
                rows: Dict[int, List[dict]] = {}
                for word in words:
                    rows.setdefault(int(round(float(word.get("top", 0)) / 4.0)), []).append(word)
                page_gap_lines = 0
                page_lines = 0
                for row_words in rows.values():
                    row_words.sort(key=lambda w: float(w.get("x0", 0)))
                    if len(row_words) < 2:
                        continue
                    page_lines += 1
                    gaps = [float(row_words[i + 1].get("x0", 0)) - float(row_words[i].get("x1", 0)) for i in range(len(row_words) - 1)]
                    if gaps and max(gaps) > 55 and len(row_words) >= 4:
                        # Ensure both sides have at least two words (a real second column, not a right-aligned date).
                        max_index = gaps.index(max(gaps))
                        left_count = max_index + 1
                        right_count = len(row_words) - left_count
                        if left_count >= 2 and right_count >= 2:
                            page_gap_lines += 1
                gap_lines_total += page_gap_lines
                lines_total += page_lines
                if page_lines:
                    content_pages += 1
                    if page_gap_lines >= 4 and page_gap_lines / max(page_lines, 1) >= 0.2:
                        multi_column_pages += 1
            except Exception:
                pass
            # Header / footer contact check.
            try:
                height = float(page.height or 792)
                top_words = page.crop((0, 0, float(page.width or 612), height * 0.085)).extract_text() or ""
                bottom_words = page.crop((0, height * 0.915, float(page.width or 612), height)).extract_text() or ""
                band = top_words + "\n" + bottom_words
                if extract_email(band) or extract_phone(band):
                    diagnostics["header_footer_contact"] = True
            except Exception:
                pass
    diagnostics["fonts"] = [name for name, _ in sorted(fonts.items(), key=lambda pair: -pair[1])[:6]]
    diagnostics["font_sizes_pt"] = [size for size, _ in sorted(sizes.items(), key=lambda pair: -pair[1])[:8]]
    diagnostics["multi_column"] = bool(multi_column_pages >= 1 and content_pages >= 1) or (
        lines_total >= 10 and gap_lines_total / max(lines_total, 1) >= 0.3
    )
    diagnostics["gap_lines"] = gap_lines_total
    diagnostics["total_lines"] = lines_total
    return diagnostics


def _docx_diagnostics(payload: bytes) -> dict:
    from docx import Document

    diagnostics: Dict[str, Any] = {
        "file_type": "docx",
        "pages": None,
        "tables": 0,
        "images": 0,
        "fonts": [],
        "font_sizes_pt": [],
        "multi_column": False,
        "header_footer_contact": False,
        "text_boxes": False,
    }
    document = Document(BytesIO(payload))
    diagnostics["tables"] = len(document.tables)
    try:
        diagnostics["images"] = len(document.inline_shapes)
    except Exception:
        diagnostics["images"] = 0
    fonts: Dict[str, int] = {}
    sizes: Dict[float, int] = {}
    for paragraph in document.paragraphs:
        for run in paragraph.runs:
            if run.font.name:
                fonts[run.font.name] = fonts.get(run.font.name, 0) + 1
            if run.font.size is not None:
                try:
                    pt = round(float(run.font.size.pt), 1)
                    sizes[pt] = sizes.get(pt, 0) + 1
                except Exception:
                    pass
    diagnostics["fonts"] = [name for name, _ in sorted(fonts.items(), key=lambda pair: -pair[1])[:6]]
    diagnostics["font_sizes_pt"] = [size for size, _ in sorted(sizes.items(), key=lambda pair: -pair[1])[:8]]
    try:
        xml = document.element.xml
        diagnostics["text_boxes"] = bool(re.search(r"<w:txbxContent\b", xml))
        cols = re.findall(r'<w:cols\b[^>]*w:num="(\d+)"', xml)
        if any(int(num) > 1 for num in cols):
            diagnostics["multi_column"] = True
    except Exception:
        pass
    try:
        header_footer_text = []
        for section in document.sections:
            for part in (section.header, section.footer, section.first_page_header, section.first_page_footer):
                if part is None:
                    continue
                for paragraph in part.paragraphs:
                    header_footer_text.append(paragraph.text)
        band = "\n".join(header_footer_text)
        if extract_email(band) or extract_phone(band):
            diagnostics["header_footer_contact"] = True
    except Exception:
        pass
    return diagnostics


def analyze_file_diagnostics(filename: str, payload: bytes) -> dict:
    extension = Path(filename or "").suffix.lower()
    try:
        if extension == ".pdf":
            return _pdf_diagnostics(payload)
        if extension == ".docx":
            return _docx_diagnostics(payload)
        if extension == ".txt":
            return {"file_type": "txt", "pages": None, "tables": 0, "images": 0, "fonts": [], "font_sizes_pt": [], "multi_column": None, "header_footer_contact": False, "text_boxes": False}
    except Exception as exc:  # diagnostics must never block upload
        return {"file_type": extension.lstrip("."), "diagnostics_error": str(exc)[:200]}
    return {"file_type": extension.lstrip(".")}


# ---------------------------------------------------------------------------
# Extraction facade (reuses CareerExtractionService)
# ---------------------------------------------------------------------------
class ResumeIntelligenceParser:
    """Validates/extracts uploads with the shared Career extractor, then parses."""

    def __init__(self):
        self.extractor = CareerExtractionService()

    def validate_and_extract(self, filename: str, payload: bytes) -> dict:
        extension = Path(filename or "").suffix.lower()
        if extension not in (".pdf", ".docx", ".txt"):
            raise ResumeParseError(
                "Unsupported file type. Upload a PDF, DOCX or TXT file.",
                code="UNSUPPORTED_FILE_TYPE",
            )
        try:
            result = self.extractor.extract_upload(filename=filename, payload=payload, allow_image_analysis=False)
        except UnsupportedCareerDocument as exc:
            message = str(exc)
            code = "FILE_TOO_LARGE" if "10 MB" in message else ("EMPTY_FILE" if "empty" in message.lower() else "INVALID_FILE")
            raise ResumeParseError(message, code=code) from exc
        except CareerDocumentExtractionError as exc:
            message = str(exc)
            lowered = message.lower()
            if "no readable text" in lowered:
                raise ResumeParseError(
                    "No readable text was found in this file. It may be a scanned image. "
                    "Upload a text-based PDF/DOCX, or paste the content into the builder.",
                    code="SCANNED_DOCUMENT",
                ) from exc
            raise ResumeParseError(
                "The file could not be read. It may be corrupt or password-protected. Try re-saving it and uploading again.",
                code="INVALID_FILE",
            ) from exc
        text = (result.extracted_text or "").strip()
        if not text:
            raise ResumeParseError(
                "No readable text was found in this file. Upload a text-based PDF/DOCX or paste your content.",
                code="SCANNED_DOCUMENT",
            )
        diagnostics = analyze_file_diagnostics(filename, payload)
        content, metadata = parse_resume_text(text)
        metadata["diagnostics"] = diagnostics
        metadata["file_type"] = extension.lstrip(".")
        metadata["filename"] = result.filename
        metadata["extraction_method"] = result.method
        metadata["extracted_text"] = text
        metadata["content_hash"] = result.content_hash
        # Layout diagnostics can lower confidence when they make automation risky.
        if diagnostics.get("multi_column") is True or diagnostics.get("text_boxes") is True:
            metadata["warnings"].append(
                "Layout diagnostics found multiple columns or text boxes. Compare the parsed content with the original and use a single-column template for exports."
            )
            metadata["requires_review"] = True
        return {
            "content": content,
            "plain_text": content_to_plain_text("RESUME", content),
            "raw_text": text,
            "metadata": metadata,
            "content_hash": result.content_hash,
            "content_type": result.content_type,
            "method": result.method,
            "filename": result.filename,
        }
