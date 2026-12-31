"""Pure text utilities for the Resume Intelligence Engine.

No Flask/DB/AI imports here: everything is deterministic and unit-testable.
"""

from __future__ import annotations

from datetime import datetime
import re
import unicodedata
from typing import Iterable, List, Optional, Sequence, Tuple

_WS_RE = re.compile(r"\s+")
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


def clean_inline(value: object, *, max_length: int | None = None) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\f\v]+", " ", text).strip()
    if max_length is not None and len(text) > max_length:
        return text[: max_length - 1].rstrip() + "…"
    return text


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
