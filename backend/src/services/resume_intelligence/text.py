"""Pure text utilities for the Resume Intelligence Engine.

No Flask/DB/AI imports here: everything is deterministic and unit-testable.
"""

from __future__ import annotations

from datetime import datetime
import re
import unicodedata
from typing import Any, Iterable, List, Optional, Sequence, Tuple

from src.config.resume_intelligence import RI_SECTION_DEFAULT_TITLES, RI_SECTION_TYPES

_WS_RE = re.compile(r"\s+")
# PDF text extraction often leaves the font's glyph id (e.g. ``(cid:127)``)
# where a bullet/checkmark should have been, along with private-use glyphs.
_ARTIFACT_GLYPHS = "\u2022\u25cf\u25aa\u25a0\u25a1\u25e6\u2023\u2219\u27a2\u27a4\u2713\u2714\u2611\u2705\u274c\u2043"
_ARTIFACT_RE = re.compile(rf"\(?\s*cid\s*:\s*\d+\s*\)?|[{_ARTIFACT_GLYPHS}]", re.I)
_MOJIBAKE_REPLACEMENTS = (
    ("â€¢", " \u2022 "),
    ("Â•", " \u2022 "),
    ("âœ“", " \u2713 "),
    ("âœ”", " \u2713 "),
    ("â€“", "\u2013"),
    ("â€”", "\u2014"),
    ("â€™", "'"),
    ("â€˜", "'"),
    ("â€œ", '"'),
    ("â€\x9d", '"'),
    ("â€¦", "\u2026"),
)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\u00ad]")
_PUA_RE = re.compile(r"[\ue000-\uf8ff]")
_PUNCT_RE = re.compile(r"[^a-z0-9+#./\-\s]")
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#./-]*")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.\-()]*)?(?:\(?\d{2,4}\)?[\s.\-]*){2,4}\d{2,4}")
_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>()]+", re.I)
_HANDLE_RE = re.compile(r"(?:linkedin\.com|github\.com|gitlab\.com|behance\.net|dribbble\.com)/[A-Za-z0-9_\-./]+", re.I)

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_MONTH_NAMES = (
    "January|February|March|April|May|June|July|August|September|October|November|December|"
    "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)


def _prepare_text(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    for source, target in _MOJIBAKE_REPLACEMENTS:
        text = text.replace(source, target)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _tidy_punctuation(text: str) -> str:
    """Remove punctuation artifacts common in extracted/AI CV fields."""
    text = re.sub(r"\s+([,;:!?])", r"\1", text)
    text = re.sub(r"\s*[·]\s*([,;:])", r"\1", text)
    text = re.sub(r"([,;:])\s*[·]\s*", r"\1 ", text)
    text = re.sub(r"(?:\s*·\s*){2,}", " · ", text)
    text = re.sub(r",\s*,+", ",", text)
    text = re.sub(r";\s*;+", ";", text)
    text = re.sub(r"\.\s*,", ".", text)
    text = re.sub(r",\s*\.", ".", text)
    text = re.sub(r"\s+\.", ".", text)
    text = re.sub(r"^[,;·|\s]+", "", text)
    text = re.sub(r"[,;·|\s]+$", "", text)
    return text.strip()


def sanitize_text(value: object) -> str:
    """Return clean single-line text with PDF/AI artifacts removed.

    Strips ``(cid:N)`` sequences, private-use/replacement characters,
    invisible controls, and stray bullet/checkmark glyphs so the renderer can
    supply real list markers instead of printing extraction debris.
    """
    text = _prepare_text(value)
    text = _ARTIFACT_RE.sub(" ", text)
    text = text.replace("\ufffd", " ")
    text = _INVISIBLE_RE.sub("", text)
    text = _CONTROL_RE.sub(" ", text)
    text = _PUA_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    return _tidy_punctuation(text)


def clean_inline(value: object, *, max_length: int | None = None) -> str:
    text = sanitize_text(value)
    if max_length is not None and len(text) > max_length:
        return text[: max_length - 1].rstrip() + "…"
    return text


def split_text_fragments(value: object, *, split_newlines: bool = True) -> List[str]:
    """Split a field containing embedded bullet/check/PDF artifacts.

    Returns clean, non-empty fragments. Used to turn corrupted strings such as
    ``"• planning. • ✓ Engaged community members"`` into separate bullets
    instead of printing the symbols inline.
    """
    text = _prepare_text(value)
    if not split_newlines:
        # Literal line breaks inside a single-line field (heading, date, ...)
        # collapse to spaces, while extracted bullet/check glyphs still break
        # the field into separate fragments below.
        text = text.replace("\n", " ")
    text = _ARTIFACT_RE.sub("\n", text)
    text = text.replace("\ufffd", "\n")
    text = _PUA_RE.sub("\n", text)
    text = _INVISIBLE_RE.sub("", text)
    text = _CONTROL_RE.sub("\n", text)
    fragments: List[str] = []
    for chunk in text.split("\n"):
        cleaned = clean_inline(chunk)
        if cleaned and not re.fullmatch(r"[,.;:·\-–—|/]+", cleaned):
            fragments.append(cleaned)
    return fragments


def normalize_text(value: object) -> str:
    """Lowercase, unicode-folded text with single spaces and safe punctuation."""
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"[_/|,;:!?()\[\]{}<>\"'`~*®™©]", " ", text)
    text = re.sub(r"[–—−]", "-", text)
    text = _PUNCT_RE.sub(" ", text)
    # Keep hyphenated compounds as separate tokens too (cross-functional -> cross functional)
    text = text.replace("-", " ")
    text = re.sub(r"\.(?!\w)", " ", text)
    return _WS_RE.sub(" ", text).strip()


def normalize_phrase(value: object) -> str:
    """Normalize a keyword/phrase for matching (keeps +, #, . for c++/c#/node.js)."""
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    text = text.replace("’", "'")
    text = re.sub(r"[^a-z0-9+#.\s]", " ", text)
    text = re.sub(r"(?<!\w)\.|\.(?!\w)", " ", text)  # strip sentence periods, keep node.js
    text = _WS_RE.sub(" ", text).strip()
    return text


SECTION_TYPE_ALIASES = {
    "summary": "summary",
    "professional_summary": "summary",
    "executive_summary": "summary",
    "profile": "summary",
    "professional_profile": "summary",
    "objective": "summary",
    "career_objective": "summary",
    "about": "summary",
    "about_me": "summary",
    "personal_statement": "summary",
    "professional_overview": "summary",
    "experience": "experience",
    "work_experience": "experience",
    "professional_experience": "experience",
    "employment": "experience",
    "employment_history": "experience",
    "work_history": "experience",
    "career_history": "experience",
    "relevant_experience": "experience",
    "professional_background": "experience",
    "teaching_experience": "experience",
    "facilitation_experience": "experience",
    "teaching_and_facilitation_experience": "experience",
    "community_and_field_experience": "experience",
    "field_experience": "experience",
    "internships": "experience",
    "internship_experience": "experience",
    "leadership_experience": "experience",
    "volunteer": "volunteer",
    "volunteering": "volunteer",
    "volunteer_experience": "volunteer",
    "community_engagement": "volunteer",
    "community_service": "volunteer",
    "community_engagement_and_volunteer_experience": "volunteer",
    "community_involvement": "volunteer",
    "education": "education",
    "academic_background": "education",
    "academic_history": "education",
    "educational_background": "education",
    "qualifications": "education",
    "academic_qualifications": "education",
    "education_and_training": "education",
    "technical_skills": "technical_skills",
    "skills_and_tools": "technical_skills",
    "technologies": "technical_skills",
    "technical_proficiencies": "technical_skills",
    "soft_skills": "soft_skills",
    "interpersonal_skills": "soft_skills",
    "personal_skills": "soft_skills",
    "skills": "skills",
    "core_skills": "skills",
    "core_competencies": "skills",
    "key_skills": "skills",
    "competencies": "skills",
    "skill_set": "skills",
    "expertise": "skills",
    "projects": "projects",
    "personal_projects": "projects",
    "selected_projects": "projects",
    "key_projects": "projects",
    "side_projects": "projects",
    "portfolio": "projects",
    "certifications": "certifications",
    "certificates": "certifications",
    "certification": "certifications",
    "licenses": "certifications",
    "licenses_and_certifications": "certifications",
    "certifications_and_licenses": "certifications",
    "training": "certifications",
    "training_and_certifications": "certifications",
    "courses": "certifications",
    "languages": "languages",
    "language_skills": "languages",
    "publications": "publications",
    "papers": "publications",
    "research": "publications",
    "research_experience": "publications",
    "memberships": "memberships",
    "professional_memberships": "memberships",
    "affiliations": "memberships",
    "professional_affiliations": "memberships",
    "associations": "memberships",
    "awards": "awards",
    "honors": "awards",
    "honours": "awards",
    "awards_and_honors": "awards",
    "awards_and_honours": "awards",
    "achievements": "awards",
    "accomplishments": "awards",
    "additional": "additional",
    "additional_information": "additional",
    "interests": "additional",
    "hobbies": "additional",
    "references": "additional",
    "other": "additional",
    "other_information": "additional",
}


def _section_key(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "_", sanitize_text(value).lower()).strip("_")


def section_type_for_text(value: object, *, allow_custom: bool = False) -> Optional[str]:
    """Best-effort mapping from a section title/type to a canonical RI type."""
    key = _section_key(value)
    if not key:
        return None
    if key == "custom":
        return "custom" if allow_custom else None
    if key in SECTION_TYPE_ALIASES:
        return SECTION_TYPE_ALIASES[key]
    if key in RI_SECTION_TYPES:
        return key
    flat = key.replace("_", " ")
    if any(word in flat for word in ("summary", "profile", "objective", "about me", "personal statement", "overview")):
        if "summary" in flat or "profile" in flat or "objective" in flat or "about" in flat:
            return "summary"
    if "volunteer" in flat or "community engagement" in flat or "community service" in flat or "community involvement" in flat:
        return "volunteer"
    if any(word in flat for word in (
        "experience", "employment", "work history", "career history",
        "teaching", "facilitation", "field", "internship",
    )):
        # Research experience is a publications-style academic section only
        # when explicitly named as research; generic teaching/field roles are
        # work experience.
        if "research" in flat and "experience" in flat and "field" not in flat:
            return "publications"
        return "experience"
    if any(word in flat for word in ("certification", "certificate", "license", "licence", "training", "course")):
        return "certifications"
    if "technical skill" in flat or "skills and tools" in flat or "technolog" in flat or "proficienc" in flat:
        return "technical_skills"
    if "soft skill" in flat or "interpersonal skill" in flat or "personal skill" in flat:
        return "soft_skills"
    if "skill" in flat or "competenc" in flat or "expertise" in flat:
        return "skills"
    if "education" in flat or "academic" in flat or "qualification" in flat:
        return "education"
    if "project" in flat or "portfolio" in flat:
        return "projects"
    if "language" in flat:
        return "languages"
    if "publication" in flat or "paper" in flat or "research" in flat:
        return "publications"
    if "award" in flat or "honor" in flat or "honour" in flat or "achievement" in flat or "accomplishment" in flat:
        return "awards"
    if "membership" in flat or "affiliation" in flat or "association" in flat:
        return "memberships"
    if any(word in flat for word in ("additional", "interest", "hobby", "hobbies", "reference", "other")):
        return "additional"
    return "custom" if allow_custom else None


_DEFAULT_SECTION_KEYS = {
    _section_key(default_title): section_type
    for section_type, default_title in RI_SECTION_DEFAULT_TITLES.items()
    if section_type != "custom"
}


def canonical_section_type(raw_type: object, title: object = "", *, allow_custom: bool = False) -> str:
    """Resolve arbitrary/alias section types into one canonical RI type."""
    type_key = _section_key(raw_type)
    if type_key == "custom":
        if allow_custom:
            # Keep deliberate user-created custom sections ("Volunteer
            # Societies"), but old AI payloads that stored a known section name
            # under the generic ``custom`` type still collapse to the canonical
            # section.
            title_key = _section_key(title)
            if title_key in SECTION_TYPE_ALIASES:
                return SECTION_TYPE_ALIASES[title_key]
            if title_key in _DEFAULT_SECTION_KEYS:
                return _DEFAULT_SECTION_KEYS[title_key]
            return "custom"
    elif type_key:
        if type_key in SECTION_TYPE_ALIASES:
            return SECTION_TYPE_ALIASES[type_key]
        if type_key in RI_SECTION_TYPES:
            return type_key
    for candidate in (title, raw_type):
        resolved = section_type_for_text(candidate, allow_custom=allow_custom)
        if resolved:
            return resolved
    return "custom" if allow_custom else "additional"


def canonical_section_title(section_type: str, raw_title: object = "", *, force_default: bool = False) -> str:
    default = RI_SECTION_DEFAULT_TITLES.get(section_type, "Section")
    title = sanitize_text(raw_title)[:120]
    if force_default:
        return default
    if section_type == "custom":
        return title or default
    if not title:
        return default
    title_type = section_type_for_text(title, allow_custom=False)
    if title_type is not None and title_type == section_type:
        return default
    # A title naming a different section type is misleading after canonicalisation.
    if title_type is not None and title_type != section_type:
        return default
    return title


def tokens(value: object) -> List[str]:
    return _TOKEN_RE.findall(normalize_text(value))


def contains_phrase(normalized_text: str, phrase: str) -> bool:
    needle = normalize_phrase(phrase)
    if not needle:
        return False
    pattern = r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])"
    return re.search(pattern, normalized_text) is not None


def count_phrase(normalized_text: str, phrase: str) -> int:
    needle = normalize_phrase(phrase)
    if not needle:
        return 0
    pattern = r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])"
    return len(re.findall(pattern, normalized_text))


def find_phrase_spans(normalized_text: str, phrases: Sequence[str]) -> List[Tuple[int, int]]:
    spans: List[Tuple[int, int]] = []
    for phrase in phrases:
        needle = normalize_phrase(phrase)
        if not needle:
            continue
        pattern = r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])"
        for match in re.finditer(pattern, normalized_text):
            spans.append((match.start(), match.end()))
    spans.sort()
    merged: List[Tuple[int, int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def context_snippets(original_text: str, variants: Sequence[str], *, limit: int = 3, window: int = 70) -> List[str]:
    """Return short excerpts around each keyword occurrence in the original text."""
    if not original_text:
        return []
    snippets: List[str] = []
    seen = set()
    for variant in variants:
        php = normalize_phrase(variant)
        if not php:
            continue
        # Match allowing flexible whitespace and punctuation between words.
        parts = [re.escape(part) for part in php.split()]
        pattern = re.compile(r"(?<![A-Za-z0-9])" + r"[^A-Za-z0-9]{1,3}".join(parts) + r"(?![A-Za-z0-9])", re.I)
        for match in pattern.finditer(original_text):
            start = max(0, match.start() - window)
            end = min(len(original_text), match.end() + window)
            snippet = re.sub(r"\s+", " ", original_text[start:end]).strip()
            prefix = "…" if start > 0 else ""
            suffix = "…" if end < len(original_text) else ""
            cleaned = f"{prefix}{snippet}{suffix}"
            key = cleaned.lower()
            if key not in seen:
                seen.add(key)
                snippets.append(cleaned)
            if len(snippets) >= limit:
                return snippets
    return snippets


def extract_email(text: str) -> Optional[str]:
    match = _EMAIL_RE.search(text or "")
    return match.group(0).rstrip(".") if match else None


def extract_phone(text: str) -> Optional[str]:
    for raw_line in (text or "").splitlines():
        line = _EMAIL_RE.sub(" ", raw_line)
        line = _URL_RE.sub(" ", line)
        line = _HANDLE_RE.sub(" ", line)
        # Remove date ranges / years before looking for phone numbers.
        line = re.sub(r"\b(?:19|20)\d{2}\s*[-–—/]\s*(?:(?:19|20)\d{2}|present|current|now|ongoing)\b", " ", line, flags=re.I)
        line = re.sub(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s*(?:19|20)\d{2}\b", " ", line, flags=re.I)
        for match in _PHONE_RE.finditer(line):
            candidate = match.group(0).strip(" .-()")
            digits = re.sub(r"\D", "", candidate)
            if not (7 <= len(digits) <= 15):
                continue
            # Require phone-like formatting or a leading + to avoid picking up IDs.
            if not (candidate.startswith("+") or re.search(r"[\s().-]", candidate) or len(digits) >= 9):
                continue
            # Reject pure year ranges / plain 8-digit dates.
            if re.fullmatch(r"(?:19|20)\d{2}[\s\-–—]*(?:19|20)\d{2}", candidate):
                continue
            if re.fullmatch(r"(?:19|20)\d{2}", digits):
                continue
            return candidate
    return None


def extract_links(text: str) -> List[str]:
    links: List[str] = []
    seen = set()
    for regex in (_URL_RE, _HANDLE_RE):
        for match in regex.finditer(text or ""):
            value = match.group(0).rstrip(".,;:)]}")
            if regex is _HANDLE_RE and not value.lower().startswith("http"):
                value = "https://" + value
            key = value.lower()
            if key not in seen:
                seen.add(key)
                links.append(value)
    return links[:6]


def extract_location(text: str) -> Optional[str]:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    for line in lines[:12]:
        if len(line) > 70 or "@" in line or "http" in line.lower():
            continue
        # Common contact line separators or explicit location label.
        labeled = re.search(r"\b(?:location|address|based in)\s*[:\-]\s*(.+)", line, re.I)
        if labeled:
            return clean_inline(labeled.group(1), max_length=80)
        if re.search(r"\b(?:Rwanda|Kenya|Uganda|Tanzania|Nigeria|Ghana|Ethiopia|South Africa|United States|USA|UK|United Kingdom|Canada|Germany|France|India|Remote)\b", line, re.I):
            if "|" in line or "·" in line:
                parts = [p.strip() for p in re.split(r"[|·]", line) if p.strip()]
                for part in parts:
                    if not extract_email(part) and not re.search(r"\d{5,}", part) and len(part) <= 50:
                        return part
            if len(line) <= 60 and not re.search(r"\d{3,}", line):
                return line
    return None


_MONTH_PATTERN = rf"(?:{_MONTH_NAMES})\.?"
_PRESENT_WORDS = r"(?:present|current|currently|now|today|ongoing)"

_DATE_RANGE_RE = re.compile(
    rf"(?:(?P<m1>{_MONTH_PATTERN})\s*[,.]?\s*)?(?P<y1>(?:19|20)\d{{2}})"
    rf"(?:\s*[/.\-]\s*(?P<m1b>\d{{1,2}}))?"
    rf"\s*(?:-|to|until|through|–|—)\s*"
    rf"(?:(?P<present>{_PRESENT_WORDS})|(?:(?P<m2>{_MONTH_PATTERN})\s*[,.]?\s*)?(?P<y2>(?:19|20)\d{{2}})(?:\s*[/.\-]\s*(?P<m2b>\d{{1,2}}))?)",
    re.I,
)
_YEAR_ONLY_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")


def _month_number(token: Optional[str]) -> int:
    if not token:
        return 1
    clean = token.strip().rstrip(".").lower()
    return MONTHS.get(clean, 1)


def parse_date_ranges(text: str) -> List[dict]:
    """Extract date ranges with start/end (year, month) tuples."""
    ranges: List[dict] = []
    for match in _DATE_RANGE_RE.finditer(text or ""):
        y1 = int(match.group("y1"))
        m1_raw = match.group("m1") or None
        if m1_raw:
            m1 = _month_number(m1_raw)
        elif match.group("m1b"):
            try:
                m1 = max(1, min(12, int(match.group("m1b"))))
            except ValueError:
                m1 = 1
        else:
            m1 = 1
        if match.group("present"):
            end = None
        else:
            y2 = int(match.group("y2"))
            m2_raw = match.group("m2") or None
            if m2_raw:
                m2 = _month_number(m2_raw)
            elif match.group("m2b"):
                try:
                    m2 = max(1, min(12, int(match.group("m2b"))))
                except ValueError:
                    m2 = 12
            else:
                m2 = 12
            end = (y2, m2)
        start = (y1, m1)
        if end and end < start:
            start, end = end, start
        if start[0] < 1950 or start[0] > 2100:
            continue
        ranges.append({"raw": match.group(0).strip(), "start": start, "end": end, "span": match.span()})
    return ranges


_SINGLE_DATE_RE = re.compile(
    rf"(?:(?P<month>{_MONTH_PATTERN})\s*[,.]?\s*)?(?P<year>(?:19|20)\d{{2}})",
    re.I,
)


def split_dates_meta(value: object, *, max_dates: int = 120, max_meta: int = 200) -> Tuple[str, str]:
    """Split a date field into (clean date range, trailing/leading meta).

    Example: ``"Feb 2020 - Jul 2020 · Ministry of Local Government (MINALOC"``
    becomes ``("Feb 2020 - Jul 2020", "Ministry of Local Government (MINALOC")``.
    """
    text = clean_inline(value)
    if not text:
        return "", ""
    ranges = parse_date_ranges(text)
    if not ranges:
        single = _SINGLE_DATE_RE.search(text)
        if not single:
            return clean_inline(text, max_length=max_dates), ""
        primary = clean_inline(single.group(0), max_length=max_dates)
        remainder = text[: single.start()] + " " + text[single.end() :]
        remainder = clean_inline(remainder)
        # A dangling month token ("Aug Jan 2024") is an extraction artifact.
        if not remainder or re.fullmatch(rf"{_MONTH_PATTERN}\.?", remainder, re.I):
            return primary, ""
        return primary, clean_inline(remainder.strip(" ·|,;:-–—"), max_length=max_meta)
    first = ranges[0]
    start, end = first["span"]
    primary = clean_inline(text[start:end], max_length=max_dates)
    remainder = _DATE_RANGE_RE.sub(" ", text)
    remainder = clean_inline(remainder.strip(" ·|,;:-–—"))
    return primary, clean_inline(remainder, max_length=max_meta)


def strip_dangling_month(value: object) -> str:
    """Remove a trailing orphaned month (e.g. ``"National Park, Aug"``)."""
    text = clean_inline(value)
    if not text:
        return ""
    cleaned = re.sub(rf"(?:[,\-–—|·]\s*)+(?:{_MONTH_PATTERN})\.?\s*$", "", text, flags=re.I)
    return clean_inline(cleaned)


def date_signature(value: object) -> str:
    ranges = parse_date_ranges(clean_inline(value))
    if not ranges:
        return ""
    first = ranges[0]
    start = first["start"]
    end = first["end"]
    end_part = f"{end[0]}-{end[1]:02d}" if end else "present"
    return f"{start[0]}-{start[1]:02d}..{end_part}"


_LOCATION_WORDS_RE = re.compile(
    r"\b(?:rwanda|kenya|uganda|tanzania|nigeria|ghana|ethiopia|south africa|remote|province|district|"
    r"city|kigali|nairobi|kampala|dakar|accra|lagos|abuja|johannesburg|cape town|united kingdom|uk|usa|"
    r"united states|canada|germany|france|india)\b",
    re.I,
)
_ORG_WORDS_RE = re.compile(
    r"\b(?:ltd|limited|inc|llc|university|authority|ministry|centre|center|foundation|project|bank|"
    r"company|group|organization|organisation|conservation|college|institute|school|council|"
    r"network|bridge|laboratory|lab|hospital|agency|commission|programme|program)\b",
    re.I,
)
_LOCATION_SPLIT_RE = re.compile(r"\s*(?:\||·)\s*")


_LOCATION_ACTION_RE = re.compile(
    r"\b(?:work\w*|support\w*|conduct\w*|train\w*|teach\w*|manage\w*|led|lead\w*|help\w*|assist\w*|"
    r"engag\w*|coordinat\w*|develop\w*|provid\w*|prepar\w*|collect\w*|record\w*|monitor\w*|"
    r"build\w*|creat\w*|organi[sz]\w*|facilitat\w*|deliver\w*|run|ran|design\w*|maintain\w*|"
    r"communicat\w*|survey\w*|register\w*|follow\w*|keep\w*|kept|contributed?|volunteer\w*)\b",
    re.I,
)


def looks_like_location(value: object) -> bool:
    """Heuristic: is this fragment a place/remote location rather than a role/org?"""
    text = clean_inline(value)
    if not text or len(text) > 90:
        return False
    if _ORG_WORDS_RE.search(text):
        return False
    return bool(_LOCATION_WORDS_RE.search(text))


def looks_like_location_fragment(value: object) -> bool:
    """Stricter check for whole bullet/fragment fields that are just a location.

    ``"• Nyabihu District, Rwanda"`` or ``"• Remote"`` should become the entry
    location, while a sentence such as ``"Supported remote teams"`` must stay
    an accomplishment bullet.
    """
    text = clean_inline(value).strip(" .,;:-")
    if not text or len(text) > 60:
        return False
    if text.casefold() == "remote":
        return True
    if len(text.split()) > 4:
        return False
    if _LOCATION_ACTION_RE.search(text):
        return False
    return looks_like_location(text)


def split_location_meta(value: object) -> Tuple[str, str]:
    """Split ``"Employer · City, Country"`` into ``("Employer", "City, Country")``.

    Only splits when the trailing segment actually looks like a location so
    organisation names containing separators/fragments are left untouched.
    """
    text = clean_inline(value)
    if not text:
        return "", ""
    parts = [clean_inline(part) for part in _LOCATION_SPLIT_RE.split(text)]
    parts = [part for part in parts if part]
    if len(parts) < 2:
        return text, ""
    candidate = parts[-1]
    if looks_like_location(candidate):
        return clean_inline(" · ".join(parts[:-1]), max_length=300), candidate
    return text, ""


def _acronym_compatible(left: str, right: str) -> bool:
    left_tokens = normalize_phrase(left).split()
    right_tokens = normalize_phrase(right).split()
    if len(left_tokens) == 1 and 2 <= len(left_tokens[0]) <= 8 and left_tokens[0].isalpha():
        initials = "".join(token[0] for token in right_tokens)
        if initials and (
            initials.startswith(left_tokens[0]) or left_tokens[0].startswith(initials)
        ):
            return True
    if len(right_tokens) == 1 and 2 <= len(right_tokens[0]) <= 8 and right_tokens[0].isalpha():
        initials = "".join(token[0] for token in left_tokens)
        if initials and (
            initials.startswith(right_tokens[0]) or right_tokens[0].startswith(initials)
        ):
            return True
    return False


def _headings_match(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if left == right:
        return True
    if left in right or right in left:
        return True
    return _token_overlap(left, right) >= 0.8


def _identity_tokens(value: object) -> set[str]:
    stop = {
        "of", "the", "and", "for", "to", "in", "at", "on", "a", "an",
        "de", "du", "des", "la", "le", "et", "with", "from",
    }
    return {
        token for token in normalize_phrase(value).split()
        if token and token not in stop and len(token) > 1
    }


def _token_overlap(left: object, right: object) -> float:
    left_tokens = _identity_tokens(left)
    right_tokens = _identity_tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / min(len(left_tokens), len(right_tokens))


def _entry_content_tokens(entry: dict) -> set[str]:
    values: List[object] = [entry.get("text") or ""]
    for bullet in entry.get("bullets") or []:
        if isinstance(bullet, dict):
            values.append(bullet.get("text") or "")
        elif isinstance(bullet, str):
            values.append(bullet)
    tokens: set[str] = set()
    for value in values:
        tokens.update(_identity_tokens(value))
    return tokens


def _content_overlap(left: dict, right: dict) -> float | None:
    left_tokens = _entry_content_tokens(left)
    right_tokens = _entry_content_tokens(right)
    if not left_tokens or not right_tokens:
        return None
    return len(left_tokens & right_tokens) / min(len(left_tokens), len(right_tokens))


def _sub_match(left_sub: str, right_sub: str, *, threshold: float = 0.6) -> bool:
    if not left_sub or not right_sub:
        return False
    return (
        left_sub == right_sub
        or left_sub in right_sub
        or right_sub in left_sub
        or _token_overlap(left_sub, right_sub) >= threshold
    )


def entries_are_duplicates(left: dict, right: dict) -> bool:
    """Conservative duplicate check for normalised CV entry dictionaries.

    The same role often appears once in ``experience`` and again in alias
    sections such as teaching/facilitation/community/field experience. Matching
    requires a shared title plus either a matching employer/date or strongly
    overlapping content, so distinct entries with a generic title are kept.
    """
    left_heading = normalize_phrase(left.get("heading") or "")
    right_heading = normalize_phrase(right.get("heading") or "")
    left_sub = normalize_phrase(left.get("subheading") or "")
    right_sub = normalize_phrase(right.get("subheading") or "")
    left_dates = date_signature(left.get("dates") or "")
    right_dates = date_signature(right.get("dates") or "")
    overlap = _content_overlap(left, right)

    if left_heading and right_heading:
        if not _headings_match(left_heading, right_heading):
            return False
        if _sub_match(left_sub, right_sub):
            return True
        if left_dates and right_dates and left_dates == right_dates:
            if not left_sub or not right_sub:
                return True
            if _acronym_compatible(left_sub, right_sub):
                return True
            if overlap is not None and overlap >= 0.35:
                return True
            return False
        if overlap is not None and overlap >= 0.5:
            return True
        if not left_sub and not right_sub and not left_dates and not right_dates:
            return bool(overlap is not None and overlap >= 0.8)
        return False

    if bool(left_heading) != bool(right_heading):
        # One copy lost its title during extraction. Only merge when the
        # employer and dates both agree and the content is compatible.
        if (
            left_sub
            and right_sub
            and (_sub_match(left_sub, right_sub) or _acronym_compatible(left_sub, right_sub))
            and left_dates
            and right_dates
            and left_dates == right_dates
            and (overlap is None or overlap >= 0.3)
        ):
            return True
        return False

    if left_sub and right_sub:
        if _sub_match(left_sub, right_sub, threshold=0.75) and (
            (left_dates and right_dates and left_dates == right_dates)
            or not left_dates
            or not right_dates
        ):
            return True
    if not left_sub and not right_sub:
        if overlap is not None and overlap >= 0.8:
            return True
    return False


def bullet_key(value: object) -> str:
    return normalize_phrase(value)


def bullets_are_duplicates(left: object, right: object) -> bool:
    """Detect repeated bullets, including truncated/rephrased extracts.

    A short bullet that is fully contained in a longer bullet from another
    copy of the same role is treated as the same item so merged entries do
    not show both ``"Conducted bird surveys"`` and
    ``"Conducted bird surveys around Lake Karago"``.
    """
    left_key = bullet_key(left)
    right_key = bullet_key(right)
    if not left_key or not right_key:
        return False
    if left_key == right_key:
        return True
    if left_key in right_key or right_key in left_key:
        shorter_words = min(len(left_key.split()), len(right_key.split()))
        return shorter_words >= 3 or min(len(left_key), len(right_key)) >= 18
    return False


def total_experience_years(ranges: Iterable[dict], *, now: Optional[datetime] = None) -> Tuple[float, int]:
    """Union overlapping experience intervals and return (years, months)."""
    now = now or datetime.utcnow()
    intervals: List[Tuple[int, int]] = []
    for item in ranges:
        start = item.get("start")
        end = item.get("end")
        if not start:
            continue
        start_idx = start[0] * 12 + (start[1] - 1)
        if end is None:
            end_idx = now.year * 12 + (now.month - 1)
        else:
            end_idx = end[0] * 12 + (end[1] - 1)
        if end_idx < start_idx:
            continue
        # Ignore ranges starting in the future beyond a year.
        intervals.append((start_idx, end_idx))
    intervals.sort()
    merged: List[List[int]] = []
    for start_idx, end_idx in intervals:
        if merged and start_idx <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end_idx)
        else:
            merged.append([start_idx, end_idx])
    months = sum(end - start for start, end in merged)
    return round(months / 12.0, 1), months


def strip_html(value: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(value or "", "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return soup.get_text("\n")


def word_count(value: str) -> int:
    return len(re.findall(r"\b[\w'+#.-]+\b", value or ""))


def dedupe(items: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for item in items:
        key = item.lower().strip()
        if key and key not in seen:
            seen.add(key)
            result.append(item.strip())
    return result


def stem_token(token: str) -> str:
    """Very small suffix stripper used only for conservative morphological matching."""
    token = token.lower()
    if len(token) <= 3:
        return token
    for suffix in ("izations", "ization", "ations", "ation", "ments", "ment", "ings", "ing", "ers", "er", "ies", "ied", "ied", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            base = token[: -len(suffix)]
            if suffix in ("ies", "ied"):
                base += "y"
            return base
    return token
