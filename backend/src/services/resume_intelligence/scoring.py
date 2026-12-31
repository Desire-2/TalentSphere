"""Deterministic Resume Intelligence scoring engine.

The engine is intentionally pure Python and side-effect free so the same code
powers persisted reports, the optimization studio's live recalculation and the
Career Agent without any AI dependency. Every point is traceable to an
explainable calculation term in the returned report.
"""

from __future__ import annotations

from datetime import datetime
import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from src.config.resume_intelligence import (
    RI_DEFAULT_WEIGHTS,
    RI_DISCLAIMER,
    RI_ENGINE_VERSION,
    RI_WEIGHT_MAX,
    RI_WEIGHT_MIN,
)

from .taxonomy import (
    ACTION_VERBS,
    DEGREE_LEVELS,
    FILLER_PHRASES,
    HARD_SKILLS,
    HARD_SKILL_INDEX,
    NEGATIVE_PHRASES,
    OTHER_KEYWORD_HINTS,
    SOFT_SKILLS,
    SOFT_SKILL_INDEX,
    STOPWORDS,
    TITLE_FAMILIES,
    WEAK_VERBS,
    canonical_variants,
    detect_degree_level,
    detect_required_degree,
    title_family_for,
)
from .text import (
    clean_inline,
    context_snippets,
    contains_phrase,
    count_phrase,
    dedupe,
    extract_email,
    extract_links,
    extract_location,
    extract_phone,
    find_phrase_spans,
    normalize_phrase,
    normalize_text,
    parse_date_ranges,
    stem_token,
    tokens,
    total_experience_years,
    word_count,
)


class ScoringConfigError(ValueError):
    """Raised for invalid weights or scoring options."""


CATEGORY_ORDER = ["hard_skills", "experience", "title", "education", "soft_skills", "other_keywords"]
CATEGORY_LABELS = {
    "hard_skills": "Hard skills",
    "experience": "Experience",
    "title": "Job title",
    "education": "Education",
    "soft_skills": "Soft skills",
    "other_keywords": "Other keywords",
}

KEYWORD_CATEGORIES = ("hard_skills", "soft_skills", "other_keywords")
CATEGORY_WEIGHT_KEY = {key: key for key in CATEGORY_ORDER}

_SENIORITY = {
    "intern": 0, "internship": 0, "trainee": 0,
    "graduate": 1, "entry": 1, "junior": 1, "jr": 1, "associate": 1, "assistant": 1,
    "senior": 3, "sr": 3,
    "lead": 4, "principal": 4, "staff": 4,
    "head": 5, "director": 5, "chief": 5, "vp": 5,
}
_DEFAULT_SENIORITY = 2
_TITLE_FILLER = {"of", "and", "the", "a", "an", "for", "in", "at"}

_TITLE_KEYWORDS = (
    "engineer", "developer", "manager", "analyst", "designer", "specialist", "consultant", "coordinator",
    "officer", "director", "lead", "accountant", "architect", "administrator", "scientist", "recruiter",
    "associate", "assistant", "representative", "executive", "officer", "technician", "strategist",
    "writer", "editor", "producer", "controller", "auditor", "nurse", "teacher", "lecturer", "trainer",
    "supervisor", "head", "owner", "programmer", "tester", "sre", "swe", "sde", "pharmacist", "doctor",
)

_SECTION_HEADING_ALIASES = {
    "summary": ("summary", "professional summary", "profile", "professional profile", "about", "about me", "objective", "career objective", "personal statement", "executive summary"),
    "experience": ("experience", "work experience", "professional experience", "employment", "employment history", "work history", "career history", "relevant experience"),
    "education": ("education", "academic background", "academic history", "educational background", "qualifications", "academic qualifications"),
    "skills": ("skills", "technical skills", "core skills", "core competencies", "key skills", "skills & tools", "skills and tools", "technologies", "technical proficiencies", "competencies"),
    "projects": ("projects", "personal projects", "selected projects", "key projects", "side projects"),
    "certifications": ("certifications", "certificates", "certification", "licenses", "licenses & certifications", "certifications & licenses"),
    "languages": ("languages", "language skills"),
    "volunteer": ("volunteer", "volunteering", "volunteer experience", "community involvement", "community service"),
    "publications": ("publications", "papers", "research", "research experience"),
    "memberships": ("memberships", "professional memberships", "affiliations", "professional affiliations", "associations"),
    "awards": ("awards", "honors", "honours", "awards & honors", "achievements", "accomplishments"),
    "additional": ("additional information", "additional", "interests", "hobbies", "references", "other"),
}
_SECTION_ALIAS_LOOKUP: Dict[str, str] = {}
for _canonical, _aliases in _SECTION_HEADING_ALIASES.items():
    _SECTION_ALIAS_LOOKUP[_canonical] = _canonical
    for _alias in _aliases:
        _SECTION_ALIAS_LOOKUP[normalize_phrase(_alias)] = _canonical

_CORE_SECTION_LABELS = {
    "summary": "Summary/Profile",
    "experience": "Experience",
    "education": "Education",
    "skills": "Skills",
    "projects": "Projects",
    "certifications": "Certifications",
}

_TYPO_MAP = {
    "recieve": "receive", "seperate": "separate", "managment": "management", "enviroment": "environment",
    "acheive": "achieve", "definately": "definitely", "occured": "occurred", "responsibilty": "responsibility",
    "experiance": "experience", "langauge": "language", "developement": "development", "buisness": "business",
    "commited": "committed", "succesful": "successful", "accomodate": "accommodate", "neccessary": "necessary",
    "recieved": "received", "acheived": "achieved", "managment": "management", "profesional": "professional",
}


# ---------------------------------------------------------------------------
# Configuration validation
# ---------------------------------------------------------------------------
def validate_weights(weights: Optional[dict] = None) -> Tuple[Dict[str, float], Dict[str, float], List[str]]:
    """Validate and normalise weights. Returns (effective, requested, notes)."""
    requested: Dict[str, float] = {key: float(value) for key, value in RI_DEFAULT_WEIGHTS.items()}
    notes: List[str] = []
    if weights is not None:
        if not isinstance(weights, dict):
            raise ScoringConfigError("Weights must be an object with category names and numbers.")
        for key, value in weights.items():
            if key not in RI_DEFAULT_WEIGHTS:
                raise ScoringConfigError(
                    f"Unknown scoring category '{key}'. Allowed categories: {', '.join(CATEGORY_ORDER)}."
                )
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ScoringConfigError(f"Weight for '{key}' must be a number between {RI_WEIGHT_MIN} and {RI_WEIGHT_MAX}.")
            if not math.isfinite(float(value)) or float(value) < RI_WEIGHT_MIN or float(value) > RI_WEIGHT_MAX:
                raise ScoringConfigError(f"Weight for '{key}' must be between {RI_WEIGHT_MIN} and {RI_WEIGHT_MAX}.")
            requested[key] = float(value)
    total = sum(requested.values())
    if total <= 0:
        raise ScoringConfigError("At least one scoring weight must be greater than zero.")
    if abs(total - 100.0) > 0.01:
        notes.append(f"Weights summed to {total:g}; they were normalised to 100.")
    normalized = {key: round(requested[key] / total * 100.0, 4) for key in CATEGORY_ORDER}
    # Make rounded values sum to exactly 100.
    drift = round(100.0 - sum(normalized.values()), 4)
    if drift:
        largest = max(CATEGORY_ORDER, key=lambda key: normalized[key])
        normalized[largest] = round(normalized[largest] + drift, 4)
    return normalized, requested, notes


def normalize_exclusions(exclude_keywords: Optional[Iterable[str]]) -> Set[str]:
    result: Set[str] = set()
    for raw in exclude_keywords or []:
        normalized = normalize_phrase(raw)
        if not normalized:
            continue
        canonical = HARD_SKILL_INDEX.get(normalized) or SOFT_SKILL_INDEX.get(normalized) or normalized
        result.add(normalize_phrase(canonical))
        result.add(normalized)
    return result


# ---------------------------------------------------------------------------
# Job requirement extraction
# ---------------------------------------------------------------------------
def _skill_items_from_index(text: str, norm_text: str, groups: Dict[str, List[str]]) -> List[dict]:
    items: List[dict] = []
    for canonical in groups:
        variants = canonical_variants(groups, canonical)
        spans = find_phrase_spans(norm_text, variants)
        if not spans:
            continue
        matched_variants = [variant for variant in variants if count_phrase(norm_text, variant) > 0]
        items.append({
            "keyword": canonical,
            "canonical": canonical,
            "frequency_jd": len(spans),
            "matched_variants": matched_variants,
            "variants": variants,
            "source": "taxonomy",
        })
    items.sort(key=lambda item: (-item["frequency_jd"], item["canonical"]))
    return items


_TRIGGER_RE = re.compile(
    r"(?:experience (?:with|in|using)|proficien(?:t|cy) (?:with|in)|knowledge of|familiarity with|"
    r"skilled in|expertise in|hands[- ]on (?:experience )?with|working with|strong (?:skills )?in|"
    r"required skills?|technical skills?|must have)\s*:?\s*([^\n.;]{3,220})",
    re.I,
)


def _heuristic_skill_phrases(text: str, norm_text: str, known_canonicals: Set[str]) -> List[dict]:
    """Conservative extraction of requirements not covered by the taxonomy."""
    found: List[dict] = []
    seen: Set[str] = set()

    def _add(phrase: str, source: str) -> None:
        cleaned = clean_inline(phrase, max_length=60).strip(" -•,;:")
        if not cleaned or len(cleaned) < 2:
            return
        norm = normalize_phrase(cleaned)
        if not norm or norm in seen:
            return
        if norm in HARD_SKILL_INDEX or norm in SOFT_SKILL_INDEX or norm in STOPWORDS:
            return
        words = norm.split()
        if len(words) > 4:
            return
        if all(word in STOPWORDS or word in {"with", "and", "the", "for"} for word in words):
            return
        if words[0] in {"ability", "strong", "excellent", "good", "great", "working", "experience", "knowledge", "understanding", "familiarity", "proficiency", "proficient", "skilled", "expertise", "exposure"}:
            return
        if not re.search(r"[a-zA-Z]", cleaned):
            return
        # Skip if a known taxonomy skill covers this phrase.
        if any(contains_phrase(norm, canonical) or contains_phrase(canonical, norm) for canonical in known_canonicals):
            return
        freq = max(1, count_phrase(norm_text, norm))
        seen.add(norm)
        found.append({
            "keyword": norm,
            "canonical": norm,
            "frequency_jd": freq,
            "matched_variants": [norm],
            "variants": [norm],
            "source": source,
        })

    for match in _TRIGGER_RE.finditer(text or ""):
        segment = match.group(1)
        for part in re.split(r",|;|\band\b|\bor\b|\bplus\b", segment, flags=re.I):
            part = part.strip(" .:-")
            part = re.sub(r"^(?:a|an|the)\s+", "", part, flags=re.I)
            if not part or len(part) > 45:
                continue
            # Keep leading-proper-noun/technical phrases; avoid full sentences.
            words = part.split()
            if len(words) > 4:
                continue
            if words[0].lower() in {"familiarity", "experience", "knowledge", "understanding", "ability", "strong", "proficiency", "expertise", "skills", "skill", "working", "hands", "exposure", "proficient", "skilled"}:
                continue
            if "/" in part:
                # Slash compounds such as CI/CD, UI/UX or TCP/IP are taxonomy
                # terms on their own; only take them when the whole compound is
                # short and looks like an acronym pair.
                if not re.fullmatch(r"[A-Za-z0-9.+#]+(?:/[A-Za-z0-9.+#]+)+", part):
                    continue
                if len(part) > 18:
                    continue
            _add(part, "trigger")

    # Repeated technical-looking tokens/acronyms (e.g., "Selenium" already known; "SAP" etc.)
    for match in re.finditer(r"\b[A-Z][A-Z0-9]{2,}(?:\.[A-Z]+)?\b", text or ""):
        token = match.group(0)
        if token in {"API", "APIS", "SQL", "CRM", "ERP", "KPI", "KPIS", "SLA", "SLAS", "FAQ", "FAQS", "EU", "US", "UK", "USA", "CEO", "CTO", "CFO", "HR", "IT", "PR", "QA", "UI", "UX", "MVP", "POC", "URL", "PDF", "DOCX", "B2B", "B2C", "SAAS", "AWS", "GCP", "SQL", "REST"}:
            continue
        if count_phrase(norm_text, normalize_phrase(token)) >= 2:
            _add(token.lower(), "acronym")
    return found


_EXPERIENCE_PATTERNS = (
    re.compile(r"(?:at least|minimum(?: of)?|min\.?|over|more than)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)(?:\s+of)?(?:\s+[\w-]+){0,4}\s+(?:experience|exp)\b", re.I),
    re.compile(r"(\d{1,2})\s*\+\s*(?:years?|yrs?)(?:\s+of)?(?:\s+[\w-]+){0,4}\s+(?:experience|exp)\b", re.I),
    re.compile(r"(\d{1,2})\s*(?:-|to|–|—)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)(?:\s+of)?(?:\s+[\w-]+){0,4}\s+(?:experience|exp)\b", re.I),
    re.compile(r"(\d{1,2})\s*(?:years?|yrs?)\s+(?:of\s+)?(?:proven\s+|relevant\s+|professional\s+|work\s+|hands[- ]on\s+|industry\s+){0,3}(?:experience|exp)\b", re.I),
    re.compile(r"(?:experience|exp)\s*(?:of|:)?\s*(?:at least|minimum(?: of)?)?\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.I),
)


def extract_required_experience(text: str) -> dict:
    best: Optional[dict] = None
    for pattern in _EXPERIENCE_PATTERNS:
        for match in pattern.finditer(text or ""):
            groups = [g for g in match.groups() if g is not None]
            try:
                years = min(int(value) for value in groups)
            except ValueError:
                continue
            if years < 0 or years > 40:
                continue
            start = max(0, match.start() - 80)
            end = min(len(text), match.end() + 80)
            window = (text or "")[start:end].lower()
            candidate = {
                "required_years": float(years),
                "evidence": clean_inline(match.group(0), max_length=160),
                "preferred_only": "preferred" in window and "required" not in window,
            }
            if best is None or years > best["required_years"]:
                best = candidate
    if best is None:
        return {"required_years": None, "evidence": None, "preferred_only": False}
    return best


def extract_job_title(text: str, title_hint: Optional[str] = None) -> str:
    if title_hint and str(title_hint).strip():
        return clean_inline(title_hint, max_length=140)
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    for line in lines[:40]:
        match = re.match(r"^(?:job title|position|role|title)\s*[:\-]\s*(.+)$", line, re.I)
        if match:
            value = match.group(1).strip(" -–—")
            if 2 <= len(value) <= 120:
                return clean_inline(value, max_length=140)
    match = re.search(r"\b(?:hiring|seeking|looking for)\s+(?:a|an)\s+([A-Z][A-Za-z0-9/&+.\- ]{2,70})", text or "")
    if match:
        return clean_inline(match.group(1).strip(" .-–—,"), max_length=140)
    if lines:
        first = lines[0].strip(" -–—•")
        if 2 <= len(first) <= 90 and first.count(":") == 0 and len(first.split()) <= 12 and not first.endswith("."):
            lowered = first.lower()
            if lowered not in {"job description", "about us", "about the role", "about the company", "overview", "description"} and not re.search(r"https?://|www\.|@", first):
                return clean_inline(first, max_length=140)
    return ""


_OTHER_STOPWORDS = {
    "familiarity", "proficiency", "proficient", "junior", "senior", "scalable", "scalability", "computer",
    "science", "degree", "bachelor", "bachelor's", "master", "master's", "phd", "equivalent", "related",
    "field", "bonus", "nice", "have", "has", "had", "using", "use", "uses", "tools", "ability", "able",
    "years", "year", "plus", "etc", "strong", "excellent", "advanced", "basic", "working", "work",
    "demonstrated", "proven", "track", "record", "successful", "candidate", "ideal", "similar", "relevant",
    "mentor", "mentoring", "junior", "juniors", "growing", "fast", "paced", "fast-paced", "collaborative",
    "dynamic", "exciting", "mission", "mission-driven", "impactful", "meaningful", "world", "class",
    "highly", "motivated", "self", "starter", "detail", "oriented", "results", "driven", "passionate",
    "passion", "join", "help", "helping", "build", "building", "scalable", "reliable", "secure", "modern",
    "best", "practices", "practice", "design", "designing", "develop", "developing", "maintain", "support",
    "improve", "improving", "ensure", "ensuring", "deliver", "delivering", "collaborate", "collaborating",
    "contribute", "contributing", "drive", "driving", "own", "owning", "write", "writing", "review", "reviews",
    "code", "codes", "coding", "clean", "well", "written", "verbal", "written", "required", "preferred",
    "requirements", "responsibilities", "qualifications", "overview", "role", "position", "job", "company",
    "team", "teams", "benefits", "salary", "apply", "application", "opportunity", "employer", "equal",
    "remote", "hybrid", "onsite", "office", "full", "time", "part", "contract", "location", "country",
    "cities", "city", "region", "africa", "rwanda", "kenya", "worldwide", "global",
    # Common job-description verbs and generic nouns that are never skills.
    "requires", "require", "requiring", "engineering", "engineer", "engineers",
    "products", "product", "services", "service", "looking", "wanted", "needed",
    "need", "needs", "applicants", "applicant", "includes", "including", "include",
}


def _extract_other_keywords(text: str, norm_text: str, matched_items: Sequence[dict], title: str) -> List[dict]:
    covered_tokens: Set[str] = set()
    covered_phrases: Set[str] = set()
    for item in matched_items:
        for variant in item.get("variants", [item.get("keyword", "")]):
            covered_phrases.add(normalize_phrase(variant))
            covered_tokens.update(normalize_phrase(variant).split())
    for token in normalize_phrase(title or "").split():
        covered_tokens.add(token)
        covered_tokens.add(stem_token(token))

    all_tokens = tokens(text)
    freq: Dict[str, int] = {}
    first_pos: Dict[str, int] = {}
    raw_tokens_by_norm: Dict[str, str] = {}
    for index, token in enumerate(all_tokens):
        if len(token) < 4 or token.isdigit():
            continue
        if token in STOPWORDS or token in covered_tokens or token in _OTHER_STOPWORDS:
            continue
        if stem_token(token) in STOPWORDS or stem_token(token) in covered_tokens or stem_token(token) in _OTHER_STOPWORDS:
            continue
        # Skip tokens that are only a plural/inflected form of a covered word.
        if token.endswith("s") and token[:-1] in covered_tokens:
            continue
        freq[token] = freq.get(token, 0) + 1
        first_pos.setdefault(token, index)
        raw_tokens_by_norm.setdefault(token, token)

    results: List[dict] = []
    seen: Set[str] = set()

    def _add(norm_keyword: str, frequency: int, source: str) -> None:
        if not norm_keyword or norm_keyword in seen or len(norm_keyword) < 3:
            return
        if norm_keyword in STOPWORDS or norm_keyword in covered_phrases:
            return
        words = norm_keyword.split()
        if any(word in STOPWORDS for word in words):
            return
        if any(norm_keyword in phrase or phrase in norm_keyword for phrase in covered_phrases if len(phrase) >= 4):
            return
        seen.add(norm_keyword)
        results.append({
            "keyword": norm_keyword,
            "canonical": norm_keyword,
            "frequency_jd": max(1, int(frequency)),
            "matched_variants": [norm_keyword],
            "variants": [norm_keyword],
            "source": source,
        })

    for hint in OTHER_KEYWORD_HINTS:
        norm_hint = normalize_phrase(hint)
        count = count_phrase(norm_text, norm_hint)
        if count:
            _add(norm_hint, count, "hint")

    repeated = sorted(
        ((token, count) for token, count in freq.items() if count >= 2 and len(token) >= 4),
        key=lambda pair: (-pair[1], first_pos.get(pair[0], 0), pair[0]),
    )
    for token, count in repeated:
        if stem_token(token) in {"manage", "develop", "build", "create", "support", "work", "ensure", "provide"}:
            continue
        _add(token, count, "frequency")
        if len(results) >= 24:
            break

    # A few single-occurrence domain-looking words near the end if still short.
    if len(results) < 12:
        singles = sorted(
            ((token, first_pos.get(token, 0)) for token, count in freq.items() if count == 1 and len(token) >= 5 and token not in {r[0] for r in seen}),
            key=lambda pair: (pair[1], pair[0]),
        )
        for token, _ in singles:
            if token.isdigit() or stem_token(token) in {"manage", "develop", "build", "create", "provide", "ensure", "support", "include", "require", "prefer"}:
                continue
            _add(token, 1, "frequency")
            if len(results) >= 18:
                break
    return results[:24]


def extract_job_requirements(job_text: str, *, title_hint: Optional[str] = None, metadata: Optional[dict] = None) -> dict:
    """Deterministically extract target title, skills, education and experience."""
    text = job_text or ""
    norm_text = normalize_text(text)
    metadata = metadata or {}
    title = extract_job_title(text, title_hint or metadata.get("title"))
    hard_items = _skill_items_from_index(text, norm_text, HARD_SKILLS)
    soft_items = _skill_items_from_index(text, norm_text, SOFT_SKILLS)
    known = {item["canonical"] for item in hard_items} | {item["canonical"] for item in soft_items}
    known_phrases = set(known)
    for item in hard_items + soft_items:
        known_phrases.update(item.get("variants", []))
    heuristic = _heuristic_skill_phrases(text, norm_text, known_phrases)
    existing_norms = set()
    for item in hard_items + soft_items:
        existing_norms.update(normalize_phrase(v) for v in [item["canonical"]] + item.get("variants", []))
    for item in heuristic:
        if item["canonical"] in existing_norms:
            continue
        # Do not add heuristic phrases whose words are all part of an existing skill.
        if any(item["canonical"] in variant for variant in existing_norms):
            continue
        hard_items.append(item)
        existing_norms.add(item["canonical"])
    hard_items.sort(key=lambda item: (-item["frequency_jd"], item["canonical"]))
    soft_items.sort(key=lambda item: (-item["frequency_jd"], item["canonical"]))
    other_items = _extract_other_keywords(text, norm_text, hard_items + soft_items, title)
    education = detect_required_degree(text)
    experience = extract_required_experience(text)
    return {
        "title": title,
        "title_normalized": normalize_phrase(title),
        "hard_skills": hard_items,
        "soft_skills": soft_items,
        "other_keywords": other_items,
        "education": education,
        "experience": experience,
        "extracted": {
            "word_count": word_count(text),
            "hard_skill_count": len(hard_items),
            "soft_skill_count": len(soft_items),
            "other_keyword_count": len(other_items),
        },
    }


# ---------------------------------------------------------------------------
# Keyword matching
# ---------------------------------------------------------------------------
def _suffix_variants(phrase: str) -> List[str]:
    parts = phrase.split()
    if not parts:
        return []
    last = parts[-1]
    forms = {last}
    if last.endswith("y") and len(last) > 2:
        forms.add(last[:-1] + "ies")
        forms.add(last[:-1] + "ied")
    if last.endswith("e"):
        forms.add(last + "s")
        forms.add(last + "d")
        forms.add(last[:-1] + "ing")
    else:
        forms.add(last + "s")
        forms.add(last + "es")
        forms.add(last + "ed")
        forms.add(last + "ing")
        if len(last) > 2 and last[-1] not in "aeiouwxy":
            forms.add(last + last[-1] + "ed")
            forms.add(last + last[-1] + "ing")
    forms.add(stem_token(last))
    return [normalize_phrase(" ".join(parts[:-1] + [form])) for form in forms if form]


def _token_dice(a: Sequence[str], b: Sequence[str]) -> float:
    set_a, set_b = set(a), set(b)
    if not set_a or not set_b:
        return 0.0
    return 2.0 * len(set_a & set_b) / (len(set_a) + len(set_b))


def _semantic_morphological_match(variants: Sequence[str], resume_norm: str, resume_tokens_list: Sequence[str], resume_stems: Dict[str, List[str]]) -> Optional[Tuple[str, int]]:
    for variant in variants:
        v_tokens = variant.split()
        if not v_tokens:
            continue
        if len(v_tokens) == 1:
            base = v_tokens[0]
            stem = stem_token(base)
            for candidate in resume_stems.get(stem, []):
                if candidate != base:
                    return candidate, count_phrase(resume_norm, candidate)
            for form in _suffix_variants(variant):
                if form != variant and count_phrase(resume_norm, form) > 0:
                    return form, count_phrase(resume_norm, form)
        else:
            n = len(v_tokens)
            target_stems = [stem_token(token) for token in v_tokens]
            # Scan token windows for stem-equivalent phrases.
            phrase = None
            count = 0
            for pos in range(0, len(resume_tokens_list) - n + 1):
                window = resume_tokens_list[pos:pos + n]
                if all(stem_token(window[i]) == target_stems[i] for i in range(n)):
                    count += 1
                    if phrase is None:
                        phrase = " ".join(window)
            if phrase is not None:
                return phrase, count
    return None


def _partial_match(item: dict, resume_tokens_list: Sequence[str], resume_token_set: Set[str]) -> Optional[Tuple[str, int, float]]:
    variants = item.get("variants") or [normalize_phrase(item["canonical"])]
    # Single-token partial containment (e.g., sql -> mysql, rest -> restful).
    for variant in variants:
        v_tokens = variant.split()
        if len(v_tokens) == 1:
            keyword = v_tokens[0]
            if len(keyword) < 3:
                continue
            for candidate in resume_token_set:
                if candidate == keyword or len(candidate) < 3:
                    continue
                shorter, longer = sorted((keyword, candidate), key=len)
                if len(shorter) / len(longer) < 0.55:
                    continue
                if longer.startswith(shorter) or shorter in longer:
                    similarity = round(len(shorter) / len(longer), 2)
                    return candidate, sum(1 for tok in resume_tokens_list if tok == candidate), similarity
    # Multi-word partial: a majority of meaningful tokens present. Requiring at
    # least two shared tokens keeps generic overlap (e.g. "deep learning" vs
    # "machine learning" sharing only "learning") from earning partial credit.
    best: Optional[Tuple[str, int, float]] = None
    for variant in variants:
        v_tokens = [tok for tok in variant.split() if tok not in STOPWORDS]
        if len(v_tokens) < 2:
            continue
        present = [tok for tok in v_tokens if any(stem_token(candidate) == stem_token(tok) for candidate in resume_token_set)]
        if present and len(present) >= 2 and len(present) >= max(1, len(v_tokens) - 1) and len(present) < len(v_tokens):
            ratio = round(len(present) / len(v_tokens), 2)
            matched_phrase = " ".join(present)
            freq = sum(count_phrase(" ".join(resume_tokens_list), tok) for tok in present)
            if best is None or ratio > best[2]:
                best = (matched_phrase, max(1, freq), ratio)
    return best


def _match_keyword_item(
    item: dict,
    *,
    category: str,
    resume_text: str,
    resume_norm: str,
    resume_tokens_list: Sequence[str],
    resume_token_set: Set[str],
    resume_stems: Dict[str, List[str]],
    job_text: str,
    index: Dict[str, str],
    excluded_canonicals: Set[str],
) -> dict:
    canonical = item["canonical"]
    display = item["keyword"]
    variants = item.get("variants") or [normalize_phrase(canonical)]
    excluded = normalize_phrase(canonical) in excluded_canonicals or any(
        normalize_phrase(v) in excluded_canonicals for v in variants
    )
    frequency_jd = int(item.get("frequency_jd") or 0)
    importance = round(1.0 + 0.35 * min(max(frequency_jd - 1, 0), 4), 3)
    jd_contexts = context_snippets(job_text, variants, limit=3)
    result = {
        "keyword": display,
        "canonical": canonical,
        "category": category,
        "status": "missing",
        "method": "none",
        "credit": 0.0,
        "similarity": 0.0,
        "frequency_jd": frequency_jd,
        "frequency_resume": 0,
        "importance": importance,
        "matched_term": None,
        "excluded": excluded,
        "jd_contexts": jd_contexts,
        "resume_contexts": [],
        "source": item.get("source"),
    }
    if excluded:
        result["status"] = "excluded"
        result["method"] = "excluded"
        return result

    variants_norm = [normalize_phrase(v) for v in variants if normalize_phrase(v)]
    canonical_norm = normalize_phrase(canonical)
    spans = find_phrase_spans(resume_norm, variants_norm)
    resume_contexts = context_snippets(resume_text, variants_norm, limit=2)

    if spans:
        canonical_count = count_phrase(resume_norm, canonical_norm)
        if canonical_count > 0:
            result.update(status="matched", method="exact", credit=1.0, similarity=1.0,
                          matched_term=canonical, frequency_resume=len(spans), resume_contexts=resume_contexts)
        else:
            alias_hits = [variant for variant in variants_norm if variant != canonical_norm and count_phrase(resume_norm, variant) > 0]
            matched_term = max(alias_hits, key=lambda variant: count_phrase(resume_norm, variant)) if alias_hits else variants_norm[0]
            result.update(status="matched", method="alias", credit=1.0, similarity=0.95, matched_term=matched_term,
                          frequency_resume=len(spans), resume_contexts=resume_contexts)
        return result

    semantic = _semantic_morphological_match(variants_norm, resume_norm, resume_tokens_list, resume_stems)
    if semantic:
        term, freq = semantic
        contexts = context_snippets(resume_text, [term], limit=2)
        result.update(status="matched", method="semantic", credit=0.75, similarity=0.75, matched_term=term,
                      frequency_resume=max(1, freq), resume_contexts=contexts or resume_contexts)
        return result

    partial = _partial_match(item, resume_tokens_list, resume_token_set)
    if partial:
        term, freq, similarity = partial
        contexts = context_snippets(resume_text, [term], limit=2)
        result.update(status="partial", method="partial", credit=0.5, similarity=similarity, matched_term=term,
                      frequency_resume=max(1, freq), resume_contexts=contexts or resume_contexts)
        return result

    return result


def _summarise_items(items: Sequence[dict]) -> dict:
    matched = sum(1 for item in items if item["status"] == "matched")
    partial = sum(1 for item in items if item["status"] == "partial")
    missing = sum(1 for item in items if item["status"] == "missing")
    excluded = sum(1 for item in items if item["status"] == "excluded")
    denominator = sum(item["importance"] for item in items if not item["excluded"])
    numerator = sum(item["importance"] * item["credit"] for item in items if not item["excluded"])
    score = round(100.0 * numerator / denominator, 1) if denominator > 0 else None
    return {
        "score": score,
        "matched_count": matched,
        "partial_count": partial,
        "missing_count": missing,
        "excluded_count": excluded,
        "total_count": matched + partial + missing,
        "denominator": round(denominator, 3),
        "numerator": round(numerator, 3),
    }


# ---------------------------------------------------------------------------
# Resume profile extraction
# ---------------------------------------------------------------------------
def _guess_section_from_text(text: str, targets: Sequence[str]) -> str:
    lines = (text or "").splitlines()
    start = None
    found_type = None
    for index, line in enumerate(lines):
        candidate = normalize_phrase(line.strip(" #*-•:\t"))
        if not candidate or len(candidate) > 60:
            continue
        if candidate in _SECTION_ALIAS_LOOKUP:
            mapped = _SECTION_ALIAS_LOOKUP[candidate]
            if start is not None:
                return "\n".join(lines[start:index]).strip()
            if mapped in targets:
                start = index + 1
                found_type = mapped
                continue
        # Also accept decorated headings like "WORK EXPERIENCE" handled above.
    if start is not None:
        return "\n".join(lines[start:]).strip()
    return ""


def _detect_sections_from_text(text: str) -> Dict[str, str]:
    sections: Dict[str, List[str]] = {}
    current: Optional[str] = None
    buffer: List[str] = []
    for line in (text or "").splitlines():
        stripped = line.strip()
        candidate = normalize_phrase(stripped.strip("#*-•: \t"))
        heading: Optional[str] = None
        if stripped and len(stripped) <= 70 and candidate:
            if candidate in _SECTION_ALIAS_LOOKUP:
                heading = _SECTION_ALIAS_LOOKUP[candidate]
            else:
                # Allow "Experience (continued)" or "Skills:" style decorations.
                base = re.sub(r"\s*\((?:continued|cont\.?|cont'd)\)\s*$", "", candidate).strip()
                if base in _SECTION_ALIAS_LOOKUP and (stripped.isupper() or stripped.endswith(":") or stripped.endswith(" :")):
                    heading = _SECTION_ALIAS_LOOKUP[base]
        if heading:
            if current and buffer:
                sections.setdefault(current, []).append("\n".join(buffer).strip())
            current = heading
            buffer = []
        elif current:
            buffer.append(line)
    if current and buffer:
        sections.setdefault(current, []).append("\n".join(buffer).strip())
    return {key: "\n\n".join(parts) for key, parts in sections.items() if "".join(parts).strip()}


def _title_like(line: str) -> bool:
    norm = normalize_phrase(line)
    if not norm or len(norm) > 90:
        return False
    words = norm.split()
    if not words or len(words) > 10:
        return False
    if any(word in _TITLE_KEYWORDS for word in words):
        return True
    return False


def _extract_resume_profile(resume_text: str, resume_content: Optional[dict] = None, now: Optional[datetime] = None) -> dict:
    text = resume_text or ""
    content = resume_content if isinstance(resume_content, dict) else {}
    header = content.get("header") if isinstance(content.get("header"), dict) else {}
    titles: List[str] = []
    experience_parts: List[str] = []
    education_parts: List[str] = []
    sections_present: Set[str] = set()

    def _entry_text(entry: dict) -> str:
        pieces = [entry.get("heading"), entry.get("subheading"), entry.get("dates"), entry.get("location"), entry.get("text")]
        pieces.extend(bullet.get("text") for bullet in entry.get("bullets", []) or [] if isinstance(bullet, dict))
        return "\n".join(str(piece) for piece in pieces if piece)

    if isinstance(header.get("professional_title"), str) and header["professional_title"].strip():
        titles.append(header["professional_title"].strip())
    for section in content.get("sections", []) or []:
        if not isinstance(section, dict):
            continue
        sec_type = str(section.get("type") or "").lower()
        title_norm = normalize_phrase(section.get("title") or "")
        normalized_type = sec_type
        if normalized_type not in _SECTION_ALIAS_LOOKUP.values() and title_norm:
            mapped = _SECTION_ALIAS_LOOKUP.get(title_norm)
            if mapped in ("experience", "education", "skills", "summary", "projects", "certifications"):
                normalized_type = mapped
        mapped_type = _SECTION_ALIAS_LOOKUP.get(normalized_type, normalized_type)
        if mapped_type in ("technical_skills", "soft_skills", "competencies"):
            mapped_type = "skills"
        if mapped_type in ("experience", "education", "skills", "summary", "projects", "certifications"):
            sections_present.add(mapped_type)
        entries = [entry for entry in section.get("entries", []) or [] if isinstance(entry, dict)]
        if mapped_type == "experience":
            for entry in entries:
                if entry.get("heading") and _title_like(str(entry["heading"])):
                    titles.append(str(entry["heading"]).strip())
                experience_parts.append(_entry_text(entry))
        elif mapped_type == "education":
            for entry in entries:
                education_parts.append(_entry_text(entry))
        elif mapped_type == "projects":
            pass

    text_sections = _detect_sections_from_text(text)
    for key in text_sections:
        if key in ("experience", "education", "skills", "summary", "projects", "certifications"):
            sections_present.add(key)
    if not experience_parts and text_sections.get("experience"):
        experience_parts.append(text_sections["experience"])
    if not education_parts and text_sections.get("education"):
        education_parts.append(text_sections["education"])

    # Fallback titles from text.
    if len(titles) < 3:
        for line in text.splitlines()[:25]:
            cleaned = line.strip(" -–—•|\t")
            if not cleaned or "@" in cleaned or "http" in cleaned.lower() or re.search(r"\d{4}", cleaned):
                continue
            if _title_like(cleaned) and cleaned not in titles:
                titles.append(cleaned)
            if len(titles) >= 5:
                break
    titles = dedupe([clean_inline(title, max_length=120) for title in titles if title])[:6]

    experience_text = "\n".join(part for part in experience_parts if part).strip()
    education_text = "\n".join(part for part in education_parts if part).strip()
    date_source = experience_text if experience_text else text
    ranges = parse_date_ranges(date_source)
    if not ranges and not experience_text:
        # Last resort: scan the whole document only when no section structure exists.
        ranges = parse_date_ranges(text)
    total_years, total_months = total_experience_years(ranges, now=now) if ranges else (0.0, 0)

    degree_source = education_text if education_text else text
    degree_level, degree_evidence = detect_degree_level(degree_source)
    if degree_level is None and education_text:
        degree_level, degree_evidence = detect_degree_level(text)

    norm_tokens = tokens(text)
    stems: Dict[str, List[str]] = {}
    for token in norm_tokens:
        stems.setdefault(stem_token(token), []).append(token)

    return {
        "titles": titles,
        "experience_text": experience_text,
        "education_text": education_text,
        "date_ranges": [{"raw": item["raw"], "start": list(item["start"]), "end": list(item["end"]) if item["end"] else None} for item in ranges[:12]],
        "total_years": total_years,
        "total_months": total_months,
        "degree_level": degree_level,
        "degree_label": DEGREE_LEVELS.get(degree_level) if degree_level is not None else None,
        "degree_evidence": degree_evidence,
        "sections_present": sorted(sections_present),
        "resume_tokens": norm_tokens,
        "resume_stems": stems,
    }


# ---------------------------------------------------------------------------
# Title, experience, education scoring
# ---------------------------------------------------------------------------
def _strip_seniority(title_norm: str) -> Tuple[str, int]:
    words = [word for word in title_norm.split() if word not in _TITLE_FILLER]
    seniority = _DEFAULT_SENIORITY
    kept: List[str] = []
    for word in words:
        if word in _SENIORITY:
            seniority = max(seniority, _SENIORITY[word]) if seniority == _DEFAULT_SENIORITY else min(seniority, _SENIORITY[word]) if _SENIORITY[word] < _DEFAULT_SENIORITY else seniority
            # associate/assistant/junior should lower the default; senior/lead should raise.
            if seniority == _DEFAULT_SENIORITY:
                seniority = _SENIORITY[word]
            continue
        kept.append(word)
    base = " ".join(kept) if kept else " ".join(words)
    return base, seniority


def title_similarity(target_title: str, resume_title: str) -> dict:
    target_norm = normalize_phrase(target_title)
    resume_norm = normalize_phrase(resume_title)
    if not target_norm or not resume_norm:
        return {"similarity": 0.0, "method": "none", "family_target": None, "family_resume": None}
    if target_norm == resume_norm:
        return {"similarity": 1.0, "method": "exact", "family_target": title_family_for(target_title), "family_resume": title_family_for(resume_title)}
    target_base, target_seniority = _strip_seniority(target_norm)
    resume_base, resume_seniority = _strip_seniority(resume_norm)
    family_target = title_family_for(target_title)
    family_resume = title_family_for(resume_title)
    seniority_gap = abs(target_seniority - resume_seniority)
    seniority_multiplier = 1.0 if seniority_gap == 0 else (0.9 if seniority_gap == 1 else 0.75)
    if target_base and target_base == resume_base:
        return {
            "similarity": round(min(0.95, 0.95 * seniority_multiplier), 3),
            "method": "seniority_variant",
            "family_target": family_target,
            "family_resume": family_resume,
            "seniority_gap": seniority_gap,
        }
    dice = _token_dice(target_base.split(), resume_base.split())
    if family_target and family_target == family_resume:
        similarity = (0.72 + 0.23 * dice) * seniority_multiplier
        return {
            "similarity": round(min(0.95, similarity), 3),
            "method": "similar_title",
            "family_target": family_target,
            "family_resume": family_resume,
            "seniority_gap": seniority_gap,
        }
    # Different families: only token overlap can score, capped low.
    similarity = min(0.45, dice * 0.5)
    method = "token_overlap" if similarity > 0 else "unrelated"
    return {
        "similarity": round(similarity, 3),
        "method": method,
        "family_target": family_target,
        "family_resume": family_resume,
        "seniority_gap": seniority_gap,
    }


def _score_title(target_title: str, profile: dict) -> dict:
    target = clean_inline(target_title, max_length=140)
    resume_titles = profile.get("titles", [])
    if not target:
        return {
            "applicable": False,
            "score": None,
            "summary": "No job title could be identified in the job description.",
            "details": {"target_title": None, "resume_titles": resume_titles, "best_match": None, "similarity": 0.0, "method": "not_applicable", "candidates": [], "notes": []},
        }
    candidates = []
    for title in resume_titles:
        comparison = title_similarity(target, title)
        candidates.append({"resume_title": title, **comparison})
    candidates.sort(key=lambda item: item["similarity"], reverse=True)
    best = candidates[0] if candidates else None
    notes: List[str] = []
    if not best:
        score = 0.0
        notes.append("No professional title or headline was found on the resume.")
        details = {"target_title": target, "resume_titles": [], "best_match": None, "similarity": 0.0, "method": "not_found", "candidates": [], "notes": notes}
    else:
        score = round(best["similarity"] * 100.0, 1)
        details = {
            "target_title": target,
            "resume_titles": resume_titles,
            "best_match": best["resume_title"],
            "similarity": best["similarity"],
            "method": best["method"],
            "family_target": best.get("family_target"),
            "family_resume": best.get("family_resume"),
            "candidates": candidates[:5],
            "notes": notes,
        }
        if best["method"] == "unrelated":
            notes.append("The resume titles do not appear related to the target job title.")
        elif best.get("seniority_gap", 0) and best["seniority_gap"] >= 1:
            notes.append("The seniority level in your title differs from the job title; ensure your headline reflects your real level.")
    summary = (
        f"Title match {score:g}% — closest title '{best['resume_title']}' vs target '{target}' ({best['method']})."
        if best else f"Target title '{target}' not found on the resume."
    )
    return {"applicable": True, "score": score, "summary": summary, "details": details}


def _score_experience(req: dict, profile: dict, matched_hard_skills: Sequence[dict], job_text: str) -> dict:
    required = req.get("required_years")
    resume_years = float(profile.get("total_years") or 0.0)
    has_ranges = bool(profile.get("date_ranges"))
    experience_text = profile.get("experience_text") or ""
    has_experience_text = bool(experience_text.strip())
    sections_present = set(profile.get("sections_present") or [])
    has_experience_section = "experience" in sections_present or has_ranges or has_experience_text
    notes: List[str] = []

    # Share of matched hard skills evidenced inside the experience section.
    matched_terms = [item for item in matched_hard_skills if item.get("status") == "matched" and item.get("matched_term")]
    coverage: Optional[float] = None
    if matched_terms and has_experience_text:
        exp_norm = normalize_text(experience_text)
        evidenced = sum(1 for item in matched_terms if count_phrase(exp_norm, item.get("matched_term") or item["keyword"]) > 0 or count_phrase(exp_norm, item["keyword"]) > 0)
        coverage = round(evidenced / len(matched_terms), 3)

    applicable = bool((job_text or "").strip())
    if not applicable:
        return {
            "applicable": False,
            "score": None,
            "summary": "No job description text was provided.",
            "details": {
                "required_years": required, "required_years_evidence": req.get("evidence"),
                "resume_years": resume_years, "date_ranges": profile.get("date_ranges", []),
                "has_dated_experience": has_ranges, "has_experience_section": has_experience_section,
                "relevant_skill_coverage": coverage, "method": "not_applicable", "notes": notes,
            },
        }

    if required is not None and required > 0:
        if has_ranges:
            ratio = min(1.0, resume_years / required) if required else 1.0
            if ratio >= 1.0 and coverage is not None:
                ratio = min(1.0, ratio * (0.85 + 0.15 * coverage))
            score = round(ratio * 100.0, 1)
            method = "date_range"
            notes.append(
                f"About {resume_years:g} year(s) of dated experience found; the job asks for {required:g}+ year(s)."
            )
            if coverage is not None:
                notes.append(f"{round(coverage * 100)}% of your matched hard skills appear in the experience section.")
        elif has_experience_text:
            score = 45.0
            method = "undated_experience"
            notes.append("Experience content was found but no dated ranges could be parsed, so the required years could not be verified.")
        else:
            score = 0.0
            method = "no_experience_found"
            notes.append("No work experience was found on the resume.")
    else:
        if has_ranges:
            base = 0.95 + 0.05 * (coverage if coverage is not None else 0.6)
            score = round(min(1.0, base) * 100.0, 1)
            method = "date_range"
            notes.append(f"No specific number of years was requested; about {resume_years:g} year(s) of dated experience found.")
        elif has_experience_text:
            score = round((0.75 + 0.10 * (coverage if coverage is not None else 0.5)) * 100.0, 1)
            method = "undated_experience"
            notes.append("Experience content found without dated ranges; add dates so recruiters and parsers can verify your timeline.")
        else:
            score = 20.0 if not has_experience_section else 45.0
            method = "no_experience_found"
            notes.append("No clear work experience section was detected on the resume.")

    summary = (
        f"{resume_years:g} year(s) of dated experience vs {required:g}+ requested." if required
        else f"About {resume_years:g} year(s) of dated experience; no specific number of years requested."
    ) if has_ranges else notes[0]
    return {
        "applicable": True,
        "score": score,
        "summary": summary,
        "details": {
            "required_years": required,
            "required_years_evidence": req.get("evidence"),
            "preferred_only": bool(req.get("preferred_only")),
            "resume_years": resume_years,
            "date_ranges": profile.get("date_ranges", []),
            "has_dated_experience": has_ranges,
            "has_experience_section": has_experience_section,
            "has_experience_text": has_experience_text,
            "relevant_skill_coverage": coverage,
            "method": method,
            "notes": notes,
        },
    }


def _score_education(edu_req: dict, profile: dict) -> dict:
    required_level = edu_req.get("required_level")
    if not edu_req.get("applicable") or required_level is None:
        return {
            "applicable": False,
            "score": None,
            "summary": "The job description does not request a specific degree; this category's weight is redistributed.",
            "details": {
                "required_level": None,
                "required_label": None,
                "required_evidence": edu_req.get("evidence"),
                "field": edu_req.get("field"),
                "resume_level": profile.get("degree_level"),
                "resume_label": profile.get("degree_label"),
                "resume_evidence": profile.get("degree_evidence"),
                "applicable": False,
                "method": "not_applicable",
                "notes": ["No degree requirement found in the job description."],
            },
        }
    resume_level = profile.get("degree_level")
    notes: List[str] = []
    if resume_level is None:
        score = 15.0
        method = "not_found"
        notes.append("No degree or diploma was detected on the resume.")
    else:
        diff = resume_level - required_level
        if diff >= 0:
            score = 100.0
            method = "meets_or_exceeds"
            notes.append("Your highest qualification meets or exceeds the requested level.")
        elif diff == -1:
            score = 50.0
            method = "one_level_below"
            notes.append("Your highest qualification is one level below the requested level.")
        else:
            score = 15.0
            method = "below_required"
            notes.append("Your highest qualification is below the requested level.")
        if edu_req.get("field") and profile.get("education_text"):
            field_norm = normalize_phrase(edu_req["field"])
            if field_norm and contains_phrase(normalize_text(profile["education_text"]), field_norm):
                notes.append(f"Field of study matching '{edu_req['field']}' was found in your education section.")
    summary = (
        f"Requested: {DEGREE_LEVELS.get(required_level)}. Found: {profile.get('degree_label') or 'none detected'}."
    )
    return {
        "applicable": True,
        "score": score,
        "summary": summary,
        "details": {
            "required_level": required_level,
            "required_label": DEGREE_LEVELS.get(required_level),
            "required_evidence": edu_req.get("evidence"),
            "preferred_only": bool(edu_req.get("preferred_only")),
            "field": edu_req.get("field"),
            "resume_level": resume_level,
            "resume_label": profile.get("degree_label"),
            "resume_evidence": profile.get("degree_evidence"),
            "applicable": True,
            "method": method,
            "notes": notes,
        },
    }


# ---------------------------------------------------------------------------
# ATS formatting & content checks
# ---------------------------------------------------------------------------
def _check(key: str, label: str, status: str, detail: str, category: str) -> dict:
    return {"key": key, "label": label, "status": status, "detail": detail, "category": category}


def analyze_ats(
    resume_text: str,
    resume_content: Optional[dict] = None,
    diagnostics: Optional[dict] = None,
    job_requirements: Optional[dict] = None,
) -> dict:
    """Deterministic ATS readability/searchability diagnostics (separate from the weighted score)."""
    text = resume_text or ""
    diagnostics = diagnostics or {}
    profile = _extract_resume_profile(text, resume_content)
    checks: List[dict] = []

    email = extract_email(text)
    phone = extract_phone(text)
    location = extract_location(text)
    links = extract_links(text)

    checks.append(_check("contact_email", "Email address in resume body", "pass" if email else "fail",
                         f"Found email: {email}" if email else "Add a professional email address in the document body.", "contact"))
    checks.append(_check("contact_phone", "Phone number", "pass" if phone else "warn",
                         f"Found phone: {phone}" if phone else "Add a phone number with country code in the document body.", "contact"))
    checks.append(_check("contact_location", "Location (city / country)", "pass" if location else "warn",
                         f"Found location: {location}" if location else "Add your city and country so recruiters can confirm location or work eligibility.", "contact"))
    checks.append(_check("links", "Professional links (optional)", "pass" if links else "info",
                         "Found: " + ", ".join(links[:3]) if links else "No LinkedIn, portfolio or GitHub link found. Add one if it strengthens your application.", "contact"))

    file_type = str(diagnostics.get("file_type") or "").lower()
    if file_type in {"pdf", "docx", "txt"}:
        checks.append(_check("file_type", "Supported file format", "pass", f"Uploaded .{file_type} is a supported, text-based format.", "formatting"))
    else:
        checks.append(_check("file_type", "Supported file format", "info", "Text-only analysis: file layout checks (columns, tables, fonts) are limited for pasted text.", "formatting"))

    multi_column = diagnostics.get("multi_column")
    if multi_column is True:
        checks.append(_check("single_column", "Single-column layout", "fail", "A multi-column layout was detected. Some ATS parsers read columns out of order — switch to a single column.", "formatting"))
    elif multi_column is False:
        checks.append(_check("single_column", "Single-column layout", "pass", "No multi-column layout detected in the uploaded file.", "formatting" if file_type else "formatting"))
    else:
        checks.append(_check("single_column", "Single-column layout", "info", "Column layout cannot be verified from text. Use a single-column template when exporting.", "formatting"))

    tables = diagnostics.get("tables")
    if isinstance(tables, int):
        if tables > 0:
            checks.append(_check("tables", "Tables", "warn", f"{tables} table(s) detected. Some ATS parsers skip table cells — keep key details in plain paragraphs.", "formatting"))
        else:
            checks.append(_check("tables", "Tables", "pass", "No tables detected.", "formatting"))

    images = diagnostics.get("images")
    if isinstance(images, int):
        if images > 0:
            checks.append(_check("images", "Images / graphics", "warn", f"{images} image(s) detected. Do not place important text (contact details, skills) inside images.", "formatting"))
        elif file_type:
            checks.append(_check("images", "Images / graphics", "pass", "No embedded images detected.", "formatting"))

    if diagnostics.get("text_boxes") is True:
        checks.append(_check("text_boxes", "Text boxes", "warn", "Text boxes were detected. Move text out of text boxes into normal paragraphs.", "formatting"))

    if diagnostics.get("header_footer_contact") is True:
        checks.append(_check("header_footer_contact", "Contact details in header/footer", "warn", "Contact details appear in a header or footer. Repeat them in the document body so parsers read them reliably.", "formatting"))

    fonts = diagnostics.get("fonts")
    if isinstance(fonts, list) and fonts:
        standard = {"arial", "calibri", "helvetica", "times new roman", "georgia", "garamond", "verdana", "tahoma", "cambria", "carlito", "caladea", "liberation sans", "liberation serif", "dejavu sans", "roboto", "lato", "open sans", "aptos"}
        unusual = [font for font in fonts if str(font).strip().lower() not in standard]
        if unusual:
            checks.append(_check("fonts", "Standard fonts", "info", f"Fonts detected: {', '.join(map(str, fonts[:5]))}. Standard fonts (Arial, Calibri, Times New Roman) parse most reliably.", "formatting"))
    font_sizes = diagnostics.get("font_sizes_pt")
    if isinstance(font_sizes, list) and font_sizes:
        try:
            small = [size for size in font_sizes if float(size) < 9.5]
        except (TypeError, ValueError):
            small = []
        if small:
            checks.append(_check("font_size", "Readable font size", "warn", "Some text is smaller than 10 pt. Use 10–12 pt body text for readability.", "formatting"))
        else:
            checks.append(_check("font_size", "Readable font size", "pass", "Body text is a readable size.", "formatting"))

    # Section headings
    present = set(profile.get("sections_present") or [])
    heading_map = {
        "summary": ("summary", "Summary/Profile"),
        "experience": ("experience", "Experience"),
        "education": ("education", "Education"),
        "skills": ("skills", "Skills"),
    }
    found_labels = [label for key, (aliases_key, label) in heading_map.items() if key in present]
    missing_labels = [label for key, (aliases_key, label) in heading_map.items() if key not in present]
    core_missing = [label for key, label in (("experience", "Experience"), ("education", "Education"), ("skills", "Skills")) if key not in present]
    if not core_missing:
        checks.append(_check("standard_headings", "Standard section headings", "pass", "Found standard sections: " + ", ".join(found_labels) + (f". Consider adding: {', '.join(missing_labels)}." if missing_labels else "."), "structure"))
    else:
        checks.append(_check("standard_headings", "Standard section headings", "fail", "Missing standard section heading(s): " + ", ".join(core_missing) + ". Use conventional headings such as Experience, Education and Skills.", "structure"))

    # Word count
    wc = word_count(text)
    if wc < 200:
        checks.append(_check("word_count", "Resume length", "fail", f"{wc} words is very short. Aim for roughly 400–800 words for a one-to-two page resume.", "content"))
    elif 300 <= wc <= 850:
        checks.append(_check("word_count", "Resume length", "pass", f"{wc} words is within the recommended 300–850 word range.", "content"))
    else:
        checks.append(_check("word_count", "Resume length", "warn", f"{wc} words. Aim for roughly 400–800 words; trim older or repetitive content.", "content"))

    # Bullets and measurable results
    bullet_lines: List[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^[•●▪◦‣∙·\-*–—]\s+", stripped) or re.match(r"^\d{1,2}[.)]\s+", stripped):
            bullet_lines.append(re.sub(r"^[•●▪◦‣∙·\-*–—\d.)\s]+", "", stripped).strip())
    if resume_content and isinstance(resume_content.get("sections"), list):
        content_bullets = []
        for section in resume_content["sections"]:
            for entry in section.get("entries", []) or []:
                for bullet in entry.get("bullets", []) or []:
                    if isinstance(bullet, dict) and str(bullet.get("text") or "").strip():
                        content_bullets.append(str(bullet["text"]).strip())
        if content_bullets:
            bullet_lines = content_bullets

    date_stripped_bullets = [re.sub(r"(?:19|20)\d{2}\s*[-–—to]+\s*(?:(?:19|20)\d{2}|present|current)", " ", line, flags=re.I) for line in bullet_lines]
    measurable = [line for line in date_stripped_bullets if re.search(r"\d", line) or re.search(r"[$€£%]", line)]
    total_bullets = len(bullet_lines)
    if total_bullets == 0:
        checks.append(_check("measurable_results", "Measurable results", "warn", "No bullet points detected. Use short bullet points with real numbers, percentages or scope where truthful.", "content"))
    elif len(measurable) >= 2:
        checks.append(_check("measurable_results", "Measurable results", "pass", f"{len(measurable)} of {total_bullets} bullet points contain measurable details (numbers, %, currency).", "content"))
    elif len(measurable) == 1:
        checks.append(_check("measurable_results", "Measurable results", "warn", f"Only 1 of {total_bullets} bullet points contains a measurable detail. Add real numbers (time saved, revenue, users, %).", "content"))
    else:
        checks.append(_check("measurable_results", "Measurable results", "warn", f"None of the {total_bullets} bullet points contain measurable details. Add real numbers where truthful.", "content"))

    # Filler and negative phrases
    norm_text = normalize_text(text)
    filler_hits = [phrase for phrase in FILLER_PHRASES if contains_phrase(norm_text, phrase)]
    if filler_hits:
        checks.append(_check("filler_phrases", "Filler phrases", "warn", "Filler phrases found: " + ", ".join(filler_hits[:5]) + ". Replace them with specific evidence.", "content"))
    else:
        checks.append(_check("filler_phrases", "Filler phrases", "pass", "No common filler phrases found.", "content"))
    negative_hits = [phrase for phrase in NEGATIVE_PHRASES if contains_phrase(norm_text, phrase)]
    if negative_hits:
        checks.append(_check("negative_phrases", "Weak / passive phrasing", "warn", "Weak phrases found: " + ", ".join(negative_hits[:5]) + ". Start with strong action verbs and show the outcome.", "content"))
    else:
        checks.append(_check("negative_phrases", "Weak / passive phrasing", "pass", "No common weak phrases found.", "content"))

    # Action verbs in bullets
    if total_bullets:
        strong = 0
        for line in bullet_lines:
            first_word = (tokens(line)[:1] or [""])[0]
            if first_word in ACTION_VERBS or stem_token(first_word) in {stem_token(v) for v in ACTION_VERBS}:
                strong += 1
        ratio = strong / total_bullets
        if ratio >= 0.5:
            checks.append(_check("action_verbs", "Strong action verbs", "pass", f"{strong} of {total_bullets} bullets start with an action verb.", "content"))
        else:
            checks.append(_check("action_verbs", "Strong action verbs", "warn", f"Only {strong} of {total_bullets} bullets start with an action verb. Start bullets with words like Led, Built, Improved or Delivered.", "content"))
        long_bullets = [line for line in bullet_lines if len(line.split()) > 35]
        if long_bullets:
            checks.append(_check("bullet_length", "Bullet length", "warn", f"{len(long_bullets)} bullet point(s) exceed 35 words. Keep bullets to 1–2 lines.", "content"))
        else:
            checks.append(_check("bullet_length", "Bullet length", "pass", "Bullet points are reasonably concise.", "content"))

    # First-person pronouns
    pronoun_matches = re.findall(r"\b(?:i|me|my|mine|we|our|ours)\b", text, flags=re.I)
    if len(pronoun_matches) > 2:
        checks.append(_check("pronoun_usage", "First-person pronouns", "warn", f"{len(pronoun_matches)} first-person pronouns found. Resumes usually read better without 'I', 'me', 'my' or 'we'.", "content"))
    else:
        checks.append(_check("pronoun_usage", "First-person pronouns", "pass", "Little or no first-person pronoun usage.", "content"))

    # Heuristic spelling / grammar
    typo_hits: List[str] = []
    words_lower = re.findall(r"[a-z']+", text.lower())
    for word in words_lower:
        if word in _TYPO_MAP and word not in typo_hits:
            typo_hits.append(word)
    repeated = re.findall(r"\b([a-z]{2,})\s+\1\b", text, flags=re.I)
    if repeated:
        typo_hits.append("repeated word: " + repeated[0])
    if typo_hits:
        checks.append(_check("spelling_grammar", "Spelling & grammar (heuristic)", "warn", "Possible issues: " + "; ".join(typo_hits[:5]) + ". Proofread carefully.", "content"))
    else:
        checks.append(_check("spelling_grammar", "Spelling & grammar (heuristic)", "pass", "No common typos or repeated words detected by the heuristic check.", "content"))

    # Date consistency
    exp_details = profile.get("date_ranges") or []
    if "experience" in present or exp_details:
        if exp_details:
            checks.append(_check("date_consistency", "Experience dates", "pass", f"{len(exp_details)} dated experience range(s) found.", "structure"))
        else:
            checks.append(_check("date_consistency", "Experience dates", "warn", "No dates found in experience entries. Add MM/YYYY – MM/YYYY (or year) ranges.", "structure"))
    else:
        checks.append(_check("date_consistency", "Experience dates", "warn", "No dated work experience found.", "structure"))

    scored = [check for check in checks if check["status"] in ("pass", "warn", "fail")]
    failures = sum(1 for check in scored if check["status"] == "fail")
    warnings = sum(1 for check in scored if check["status"] == "warn")
    passed = sum(1 for check in scored if check["status"] == "pass")
    score = max(0, min(100, 100 - failures * 8 - warnings * 4))
    return {
        "score": score,
        "passed": passed,
        "warnings": warnings,
        "failures": failures,
        "summary": f"{passed} checks passed, {warnings} warning(s), {failures} issue(s).",
        "checks": checks,
        "diagnostics": {key: value for key, value in diagnostics.items() if key not in ("raw",)},
        "note": "ATS checks are readability heuristics, not a simulation of any specific applicant tracking system.",
    }


# ---------------------------------------------------------------------------
# Recommendations (five-part structure)
# ---------------------------------------------------------------------------
def _rec(index: int, *, category: str, severity: str, what: str, why: str, where: str, improve: str,
         correction: str, keyword: Optional[str] = None, target_section: Optional[str] = None,
         auto_optimizable: bool = False) -> dict:
    return {
        "id": f"rec-{index:02d}-{category}-{(keyword or 'general').replace(' ', '-')[:24]}",
        "category": category,
        "severity": severity,
        "what": what,
        "why": why,
        "where": where,
        "improve": improve,
        "correction": correction,
        "keyword": keyword,
        "target_section": target_section,
        "auto_optimizable": auto_optimizable,
    }


def _build_recommendations(
    *,
    hard_items: Sequence[dict],
    soft_items: Sequence[dict],
    other_items: Sequence[dict],
    title_result: dict,
    experience_result: dict,
    education_result: dict,
    ats: dict,
    job_title: str,
) -> List[dict]:
    recommendations: List[dict] = []
    counter = 0

    def add(**kwargs):
        nonlocal counter
        counter += 1
        recommendations.append(_rec(counter, **kwargs))

    # Missing / partial hard skills, most important first.
    priority_hard = [item for item in hard_items if item["status"] in ("missing", "partial") and not item["excluded"]]
    priority_hard.sort(key=lambda item: (-item["importance"], -item["frequency_jd"], item["keyword"]))
    for item in priority_hard[:8]:
        keyword = item["keyword"]
        freq = item["frequency_jd"]
        if item["status"] == "missing":
            add(
                category="hard_skills", severity="high" if freq >= 2 or item["importance"] >= 1.35 else "medium",
                keyword=keyword, target_section="skills", auto_optimizable=True,
                what=f"Add clear evidence of {keyword} if you genuinely have it.",
                why=f"The job description mentions {keyword} {freq} time{'s' if freq != 1 else ''}, and it does not appear on your resume.",
                where="Technical Skills section and the most relevant Work Experience bullet(s).",
                improve=f"Show a concrete example: [action verb] + what you built or delivered + how you used {keyword} + the real result (add a number only if you have one).",
                correction=f"Only add {keyword} if you have real experience, coursework or training. If you do not, leave it out and consider a short course or project first — never claim a skill you cannot discuss in an interview.",
            )
        else:
            add(
                category="hard_skills", severity="medium", keyword=keyword, target_section="skills", auto_optimizable=True,
                what=f"Strengthen how {keyword} appears on your resume.",
                why=f"The job description mentions {keyword} {freq} time{'s' if freq != 1 else ''}; your resume only shows the related term '{item.get('matched_term')}'.",
                where="Technical Skills section and the experience bullet(s) that use this skill.",
                improve=f"Use the exact term '{keyword}' where it truthfully describes your work, and show what you achieved with it.",
                correction="Do not rename a different tool as this skill. If it is only a related technology, state that clearly.",
            )

    # Soft skills (lighter touch).
    priority_soft = [item for item in soft_items if item["status"] in ("missing", "partial") and not item["excluded"]]
    priority_soft.sort(key=lambda item: (-item["importance"], item["keyword"]))
    for item in priority_soft[:4]:
        keyword = item["keyword"]
        add(
            category="soft_skills", severity="medium" if item["frequency_jd"] >= 2 else "low",
            keyword=keyword, target_section="experience", auto_optimizable=True,
            what=f"Demonstrate {keyword} with a short, real example." ,
            why=f"The job description mentions {keyword} {item['frequency_jd']} time{'s' if item['frequency_jd'] != 1 else ''}, and the phrase is not visible on your resume.",
            where="Summary and one or two Work Experience bullets.",
            improve="Describe a specific situation: what you did, who was involved, and the outcome — the word itself is less important than the evidence.",
            correction="Add it only if the example is true. Avoid simply listing soft skills without evidence.",
        )

    # Other keywords.
    priority_other = [item for item in other_items if item["status"] in ("missing", "partial") and not item["excluded"]]
    priority_other.sort(key=lambda item: (-item["importance"], -item["frequency_jd"], item["keyword"]))
    for item in priority_other[:5]:
        keyword = item["keyword"]
        add(
            category="other_keywords", severity="medium" if item["frequency_jd"] >= 2 else "low",
            keyword=keyword, target_section="experience", auto_optimizable=True,
            what=f"Work the job-specific term '{keyword}' into your resume where it truthfully applies.",
            why=f"'{keyword}' appears {item['frequency_jd']} time{'s' if item['frequency_jd'] != 1 else ''} in the job description but is missing from your resume.",
            where="Summary, Skills or the relevant Work Experience bullet(s).",
            improve="Use the same wording as the job description in a sentence that describes your real work.",
            correction="Do not keyword-stuff or add terms that do not describe your experience — recruiters and interviewers will test them.",
        )

    # Title.
    title_details = title_result.get("details", {})
    target_title = title_details.get("target_title") or job_title
    if title_result.get("applicable") and title_result.get("score") is not None and title_result["score"] < 85:
        best_title = title_details.get("best_match")
        add(
            category="title", severity="medium", keyword=target_title, target_section="header", auto_optimizable=True,
            what=f"Align your headline with the target job title '{target_title}'.",
            why=(
                f"The target title is '{target_title}', while your closest title is '{best_title}' "
                f"(similarity {round((title_details.get('similarity') or 0) * 100)}%)."
                if best_title else f"The target title '{target_title}' does not appear as a headline or job title on your resume."
            ),
            where="Name headline under your contact details, and the job titles in Work Experience.",
            improve="If your real experience supports it, use the target title or a close, truthful variant as your headline and mirror it in your summary.",
            correction="Never invent a title or seniority you did not hold. Use a factual headline such as 'Backend Developer moving into Platform Engineering' instead.",
        )

    # Experience.
    exp_details = experience_result.get("details", {})
    required_years = exp_details.get("required_years")
    if experience_result.get("applicable"):
        if required_years and not exp_details.get("has_dated_experience"):
            add(
                category="experience", severity="high", target_section="experience", auto_optimizable=False,
                what="Make your work experience dates explicit.",
                why=f"The job asks for {required_years:g}+ year(s) of experience, but no dated ranges could be read from your resume.",
                where="Start and end dates (MM/YYYY – MM/YYYY) on every Work Experience entry.",
                improve="Add a date range to each role and put your most relevant, recent role first. Quantify scope where truthful.",
                correction="Do not change or stretch employment dates. If you have gaps, address them honestly in your cover letter.",
            )
        elif required_years and (exp_details.get("resume_years") or 0) < required_years:
            add(
                category="experience", severity="high", target_section="experience", auto_optimizable=False,
                what="Show how your experience covers the requested years and scope.",
                why=f"The job asks for {required_years:g}+ year(s); your resume shows about {(exp_details.get('resume_years') or 0):g} year(s) of dated experience.",
                where="Summary, Work Experience and Projects.",
                improve="Highlight relevant projects, freelance work, internships or transferable responsibilities, and make the relevance of each role clear.",
                correction="Do not inflate years of experience. Focus on demonstrated capability and relevant scope instead.",
            )
        elif not exp_details.get("has_experience_section"):
            add(
                category="experience", severity="high", target_section="experience", auto_optimizable=False,
                what="Add a clearly labelled Experience section.",
                why="No work experience section was detected, so both ATS parsers and recruiters may miss your background.",
                where="A standard 'Work Experience' section after your summary.",
                improve="List roles with title, employer, location, dates and 2–4 achievement bullets; include internships, freelance or project work if you are early-career.",
                correction="Do not invent roles or employers. If you have no paid experience yet, use Projects, Volunteering or Coursework sections.",
            )
        elif exp_details.get("has_experience_text") and not exp_details.get("has_dated_experience"):
            add(
                category="experience", severity="medium", target_section="experience", auto_optimizable=False,
                what="Add dates to your experience entries.",
                why="Experience content exists but no date ranges could be read, which weakens recruiter scanning and may hurt parsing.",
                where="Work Experience entries.",
                improve="Add month/year ranges (for example, 'Mar 2022 – Present') consistently.",
                correction="Use your real dates only.",
            )

    # Education.
    edu_details = education_result.get("details", {})
    if education_result.get("applicable") and education_result.get("score") is not None and education_result["score"] < 100:
        required_label = edu_details.get("required_label") or "a degree"
        if edu_details.get("method") == "not_found":
            add(
                category="education", severity="medium", target_section="education", auto_optimizable=False,
                what="Add an Education section with your highest completed qualification.",
                why=f"The job requests {required_label}, but no degree or diploma was detected on your resume.",
                where="Education section.",
                improve="List the qualification, institution, location and completion year (or expected graduation date).",
                correction="Do not invent a degree or claim one you did not complete. If you have certifications, training or in-progress study, list them truthfully.",
            )
        else:
            add(
                category="education", severity="medium", target_section="education", auto_optimizable=False,
                what="Clarify your qualification relative to the requested level.",
                why=f"The job mentions {required_label}; your resume shows {edu_details.get('resume_label') or 'no detected qualification'}.",
                where="Education section and summary if relevant.",
                improve="State your degree clearly, mention relevant coursework or fields, and add any in-progress qualification with its expected date.",
                correction="Never misstate your degree level or completion status.",
            )

    # ATS checks -> recommendations for key failures/warnings.
    ats_guidance = {
        "contact_email": ("Add a professional email address in the body of the resume.", "Place it in the contact line directly under your name.", "Use a simple firstname.lastname@ email.", "Do not use an email address you do not monitor."),
        "contact_phone": ("Add a phone number with country code.", "Put it in the contact line under your name.", "Use a reachable number with country code, e.g. +250 7XX XXX XXX.", "Use only a number you are comfortable sharing with employers."),
        "contact_location": ("Add your city and country.", "Put it in the contact line under your name.", "Write 'City, Country' (and 'Open to remote' only if true).", "Do not state a work location or authorisation you do not have."),
        "single_column": ("Switch to a single-column resume layout.", "Multi-column layouts can be read out of order by ATS parsers.", "Choose a single-column template and export a fresh PDF/DOCX.", "Do not use columns, tables or sidebars for key information.".replace("Do not use columns, tables or sidebars for key information.", "Do not keep columns or sidebars for key details.")),
        "tables": ("Move information out of tables.", "Some ATS parsers skip or scramble table cells.", "Convert table content to plain headings, paragraphs and bullets.", "Do not rely on table cells to carry contact details or skills."),
        "images": ("Remove images and graphics that carry text.", "ATS parsers cannot read text inside images.", "Use plain text for your name, contact details and skills.", "Do not add a photo or icon-based rating."),
        "text_boxes": ("Move text out of text boxes.", "ATS parsers often ignore text boxes.", "Paste the content into normal paragraphs or bullets.", "Do not hide key achievements in text boxes."),
        "header_footer_contact": ("Repeat your contact details in the document body.", "Headers and footers are sometimes skipped by parsers.", "Add one contact line under your name in the body.", "Do not rely only on a header or footer for contact details."),
        "standard_headings": ("Use standard section headings (Experience, Education, Skills, Summary).", "ATS software maps sections by their headings, and non-standard titles can be missed.", "Rename non-standard headings to conventional ones.", "Keep a familiar heading even if you want a creative title."),
        "word_count": ("Bring the resume length into roughly one to two pages (about 400–800 words).", "Very short or overly long resumes reduce recruiter readability.", "Trim older or repetitive roles, or add detail about relevant projects.", "Do not pad with irrelevant content just to hit a word count."),
        "measurable_results": ("Add real, measurable details to your bullet points.", "Numbers, percentages, budgets and scope make achievements credible and easier to scan.", "Add the strongest real metric to 2–4 bullets (for example, time saved, users served, revenue, % improvement).", "If you do not have exact numbers, use accurate scope (team size, frequency, budget) or leave the placeholder for the user to fill — never invent metrics."),
        "filler_phrases": ("Replace filler phrases with specific evidence.", "Clichés such as 'team player' or 'responsible for' take space without showing impact.", "Replace each phrase with an example of what you did and the result.", "Do not substitute another cliché."),
        "negative_phrases": ("Rephrase passive or weak phrases with strong action verbs.", "Phrases like 'worked on' or 'assisted with' undersell your contribution.", "Start each bullet with an action verb (Built, Led, Improved, Delivered).", "Only use a verb that accurately describes your role."),
        "action_verbs": ("Start more bullet points with strong action verbs.", "Action verbs make your contribution clear at a glance.", "Rewrite weak bullet openings using the action verbs in your own experience.", "Do not claim actions you did not perform."),
        "bullet_length": ("Shorten long bullet points.", "Recruiters scan; 1–2 line bullets are easier to read.", "Split long bullets or move detail into a shorter achievement statement.", "Do not remove the measurable result to save space."),
        "pronoun_usage": ("Remove most first-person pronouns from the resume.", "Resumes conventionally omit 'I', 'me', 'my' and 'we'.", "Start bullets with verbs and drop 'I have' or 'My role was'.", "Keep pronouns only inside quoted material if necessary."),
        "spelling_grammar": ("Proofread and fix possible spelling or grammar issues.", "Typos create a poor impression and can confuse keyword matching.", "Search for the flagged words and read the resume aloud once.", "Do not rely on this automated heuristic as a complete grammar check."),
        "date_consistency": ("Add consistent dates to your experience entries.", "Dated experience helps recruiters verify your timeline and years of experience.", "Use MM/YYYY – MM/YYYY (or 'Present') for every role.", "Use your real dates; explain gaps honestly in a cover letter."),
    }
    for check in ats.get("checks", []):
        if check["status"] not in ("fail", "warn"):
            continue
        guidance = ats_guidance.get(check["key"])
        if not guidance:
            continue
        what, why, improve, correction = guidance
        add(
            category="ats", severity="high" if check["status"] == "fail" else "low",
            keyword=check["key"], target_section="formatting" if check["category"] == "formatting" else check["category"],
            auto_optimizable=check["key"] in ("filler_phrases", "negative_phrases", "pronoun_usage"),
            what=f"{what} ({check['detail']})", why=why, where="Resume formatting and content." if check["category"] != "contact" else "Header/contact block.",
            improve=improve, correction=correction,
        )

    return recommendations


# ---------------------------------------------------------------------------
# Public analysis entry point
# ---------------------------------------------------------------------------
_PLACEHOLDER_BRACKET_RE = re.compile(r"\[[^\[\]\n]{1,120}\]")


def strip_placeholders(text: str) -> str:
    """Remove bracketed placeholders so they can never earn keyword credit.

    Optimization suggestions that need missing information insert text such as
    ``[Add measurable result]``. Placeholders are prompts for the candidate, not
    evidence, so scoring and ATS content checks ignore them until the user
    replaces them with verified facts.
    """
    return _PLACEHOLDER_BRACKET_RE.sub(" ", text or "")


def _scrub_content_placeholders(content: Optional[dict]) -> Optional[dict]:
    if not isinstance(content, dict):
        return content

    def scrub(value: Any) -> Any:
        if isinstance(value, str):
            return _PLACEHOLDER_BRACKET_RE.sub(" ", value)
        if isinstance(value, list):
            return [scrub(item) for item in value]
        if isinstance(value, dict):
            return {key: scrub(item) for key, item in value.items()}
        return value

    return scrub(content)


def _status_for_score(score: Optional[float]) -> str:
    if score is None:
        return "not_applicable"
    if score >= 85:
        return "strong"
    if score >= 70:
        return "good"
    if score >= 50:
        return "fair"
    return "weak"


def _band_for_score(score: float) -> Tuple[str, str]:
    if score >= 85:
        return "excellent", "Excellent match"
    if score >= 70:
        return "strong", "Strong match"
    if score >= 50:
        return "fair", "Fair match"
    return "needs_work", "Needs work"


def analyze(
    resume_text: str,
    job_text: Optional[str] = None,
    *,
    job_requirements: Optional[dict] = None,
    resume_content: Optional[dict] = None,
    weights: Optional[dict] = None,
    exclude_keywords: Optional[Iterable[str]] = None,
    ats_diagnostics: Optional[dict] = None,
    options: Optional[dict] = None,
    now: Optional[datetime] = None,
) -> dict:
    """Run the full deterministic analysis and return an explainable report."""
    started = datetime.utcnow()
    options = options or {}
    # Bracketed placeholders are prompts, never evidence: strip them before
    # scoring, keyword matching, ATS checks and profile extraction.
    resume_text = strip_placeholders(resume_text or "")
    if resume_content is not None:
        resume_content = _scrub_content_placeholders(resume_content)
    job_text = job_text or ""

    requested_weights_input = weights
    normalized_weights, requested_weights, weight_notes = validate_weights(requested_weights_input)
    exclusions = normalize_exclusions(exclude_keywords)

    requirements = job_requirements or extract_job_requirements(
        job_text,
        title_hint=options.get("title_hint"),
        metadata=options.get("job_metadata"),
    )

    profile = _extract_resume_profile(resume_text, resume_content, now=now)
    resume_norm = normalize_text(resume_text)
    resume_tokens_list = profile["resume_tokens"]
    resume_token_set = set(resume_tokens_list)
    resume_stems = profile["resume_stems"]
    job_title = requirements.get("title") or ""

    matched_keywords: Dict[str, List[dict]] = {"hard_skills": [], "soft_skills": [], "other_keywords": []}
    for category, source_key, index in (
        ("hard_skills", "hard_skills", HARD_SKILL_INDEX),
        ("soft_skills", "soft_skills", SOFT_SKILL_INDEX),
        ("other_keywords", "other_keywords", {}),
    ):
        for item in requirements.get(source_key, []):
            matched = _match_keyword_item(
                item,
                category=category,
                resume_text=resume_text,
                resume_norm=resume_norm,
                resume_tokens_list=resume_tokens_list,
                resume_token_set=resume_token_set,
                resume_stems=resume_stems,
                job_text=job_text,
                index=index,
                excluded_canonicals=exclusions,
            )
            matched_keywords[category].append(matched)

    hard_items = matched_keywords["hard_skills"]
    soft_items = matched_keywords["soft_skills"]
    other_items = matched_keywords["other_keywords"]

    hard_result = _score_title(requirements.get("title") or "", profile)
    experience_result = _score_experience(requirements.get("experience") or {}, profile, hard_items, job_text)
    education_result = _score_education(requirements.get("education") or {}, profile)
    ats = analyze_ats(resume_text, resume_content, ats_diagnostics, requirements)

    category_payload: Dict[str, dict] = {}
    item_summaries = {
        "hard_skills": _summarise_items(hard_items),
        "soft_skills": _summarise_items(soft_items),
        "other_keywords": _summarise_items(other_items),
    }

    # Determine applicability for each category.
    applicability = {
        "hard_skills": bool(hard_items),
        "soft_skills": bool(soft_items),
        "other_keywords": bool(other_items),
        "title": bool(hard_result.get("applicable")),
        "experience": bool(experience_result.get("applicable")),
        "education": bool(education_result.get("applicable")),
    }
    applicable_keys = [key for key in CATEGORY_ORDER if applicability[key]]
    configured_total_applicable = sum(normalized_weights[key] for key in applicable_keys)
    effective_weights: Dict[str, float] = {}
    if applicable_keys and configured_total_applicable > 0:
        for key in CATEGORY_ORDER:
            if applicability[key]:
                effective_weights[key] = round(normalized_weights[key] / configured_total_applicable * 100.0, 4)
            else:
                effective_weights[key] = 0.0
        drift = round(100.0 - sum(effective_weights.values()), 4)
        if drift:
            largest = max(applicable_keys, key=lambda k: effective_weights[k])
            effective_weights[largest] = round(effective_weights[largest] + drift, 4)

    raw_scores = {
        "hard_skills": item_summaries["hard_skills"]["score"],
        "soft_skills": item_summaries["soft_skills"]["score"],
        "other_keywords": item_summaries["other_keywords"]["score"],
        "title": hard_result.get("score"),
        "experience": experience_result.get("score"),
        "education": education_result.get("score"),
    }

    overall = 0.0
    for key in CATEGORY_ORDER:
        score = raw_scores.get(key)
        effective = effective_weights.get(key, 0.0)
        applicable = applicability[key]
        weighted_points = round((score or 0.0) * effective / 100.0, 2) if applicable and score is not None else 0.0
        max_points = round(effective, 2)
        if applicable and score is not None:
            overall += score * effective / 100.0
        # Category-specific summary + details.
        if key in item_summaries:
            summary = item_summaries[key]
            if not applicable:
                summary_text = "No requirements in this category were found in the job description; its weight was redistributed."
            else:
                summary_text = (
                    f"{summary['matched_count']} matched, {summary['partial_count']} partial, "
                    f"{summary['missing_count']} missing."
                )
            category_payload[key] = {
                "key": key,
                "label": CATEGORY_LABELS[key],
                "weight": normalized_weights[key],
                "effective_weight": effective,
                "applicable": applicable,
                "score": score,
                "weighted_points": weighted_points,
                "max_points": max_points,
                "status": _status_for_score(score) if applicable else "not_applicable",
                "summary": summary_text,
                "matched_count": summary["matched_count"],
                "partial_count": summary["partial_count"],
                "missing_count": summary["missing_count"],
                "excluded_count": summary["excluded_count"],
                "total_count": summary["total_count"],
            }
        elif key == "title":
            category_payload[key] = {
                "key": key,
                "label": CATEGORY_LABELS[key],
                "weight": normalized_weights[key],
                "effective_weight": effective,
                "applicable": applicable,
                "score": score,
                "weighted_points": weighted_points,
                "max_points": max_points,
                "status": _status_for_score(score) if applicable else "not_applicable",
                "summary": hard_result.get("summary"),
            }
        elif key == "experience":
            category_payload[key] = {
                "key": key,
                "label": CATEGORY_LABELS[key],
                "weight": normalized_weights[key],
                "effective_weight": effective,
                "applicable": applicable,
                "score": score,
                "weighted_points": weighted_points,
                "max_points": max_points,
                "status": _status_for_score(score) if applicable else "not_applicable",
                "summary": experience_result.get("summary"),
            }
        elif key == "education":
            category_payload[key] = {
                "key": key,
                "label": CATEGORY_LABELS[key],
                "weight": normalized_weights[key],
                "effective_weight": effective,
                "applicable": applicable,
                "score": score,
                "weighted_points": weighted_points,
                "max_points": max_points,
                "status": _status_for_score(score) if applicable else "not_applicable",
                "summary": education_result.get("summary"),
            }

    overall = round(max(0.0, min(100.0, overall)), 1)
    if not applicable_keys:
        overall = 0.0
    band, band_label = _band_for_score(overall)

    recommendations = _build_recommendations(
        hard_items=hard_items,
        soft_items=soft_items,
        other_items=other_items,
        title_result=hard_result,
        experience_result=experience_result,
        education_result=education_result,
        ats=ats,
        job_title=job_title,
    )

    all_items = hard_items + soft_items + other_items
    matched_flat = [
        {key: item[key] for key in ("keyword", "category", "method", "matched_term", "frequency_jd", "frequency_resume", "similarity", "importance", "resume_contexts", "jd_contexts")}
        for item in all_items if item["status"] == "matched"
    ]
    partial_flat = [
        {key: item[key] for key in ("keyword", "category", "method", "matched_term", "frequency_jd", "frequency_resume", "similarity", "importance", "resume_contexts", "jd_contexts")}
        for item in all_items if item["status"] == "partial"
    ]
    missing_flat = [
        {key: item[key] for key in ("keyword", "category", "method", "frequency_jd", "importance", "jd_contexts")}
        for item in all_items if item["status"] == "missing"
    ]

    calculation_terms = []
    for key in CATEGORY_ORDER:
        category = category_payload[key]
        calculation_terms.append({
            "category": key,
            "label": CATEGORY_LABELS[key],
            "score": category["score"],
            "effective_weight": category["effective_weight"],
            "weighted_points": category["weighted_points"],
            "applicable": category["applicable"],
        })
    calculation_notes = list(weight_notes)
    if exclusions:
        calculation_notes.append("Excluded keywords are removed from both numerator and denominator.")
    inapplicable = [CATEGORY_LABELS[key] for key in CATEGORY_ORDER if not applicability[key]]
    if inapplicable:
        calculation_notes.append(
            "No requirements were detected for " + ", ".join(inapplicable) + "; their weights were redistributed proportionally across the remaining categories."
        )

    duration_ms = int((datetime.utcnow() - started).total_seconds() * 1000)
    report = {
        "engine_version": RI_ENGINE_VERSION,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "disclaimer": RI_DISCLAIMER,
        "score": {"overall": overall, "band": band, "band_label": band_label},
        "weights": normalized_weights,
        "requested_weights": requested_weights,
        "effective_weights": effective_weights,
        "categories": category_payload,
        "details": {
            "hard_skills": {"items": hard_items, **item_summaries["hard_skills"]},
            "soft_skills": {"items": soft_items, **item_summaries["soft_skills"]},
            "other_keywords": {"items": other_items, **item_summaries["other_keywords"]},
            "title": hard_result.get("details", {}),
            "experience": experience_result.get("details", {}),
            "education": education_result.get("details", {}),
        },
        "keywords": {
            "matched": matched_flat,
            "partial": partial_flat,
            "missing": missing_flat,
            "excluded": [
                {"keyword": item["keyword"], "category": item["category"]}
                for item in all_items if item["status"] == "excluded"
            ],
        },
        "matched": matched_flat,
        "partial": partial_flat,
        "missing": missing_flat,
        "job_requirements": {
            "title": job_title,
            "hard_skills": [{"keyword": item["keyword"], "canonical": item["canonical"], "frequency_jd": item["frequency_jd"], "source": item.get("source")} for item in requirements.get("hard_skills", [])],
            "soft_skills": [{"keyword": item["keyword"], "canonical": item["canonical"], "frequency_jd": item["frequency_jd"], "source": item.get("source")} for item in requirements.get("soft_skills", [])],
            "other_keywords": [{"keyword": item["keyword"], "frequency_jd": item["frequency_jd"], "source": item.get("source")} for item in requirements.get("other_keywords", [])],
            "education": requirements.get("education", {}),
            "experience": requirements.get("experience", {}),
        },
        "ats": ats,
        "recommendations": recommendations,
        "recruiter_tips": [
            "Tailor your headline and summary to the target role using only truthful claims.",
            "Lead each bullet with an action verb and include real numbers or scope where you have them.",
            "Use the exact wording from the job description for skills you genuinely have.",
            "Keep formatting simple: standard headings, a single column and no tables or images carrying key text.",
        ],
        "calculation": {
            "formula": "overall = Σ(category_score × effective_weight) / 100, rounded to 1 decimal",
            "terms": calculation_terms,
            "notes": calculation_notes,
            "title_formula": "similarity × 100; exact = 1.0, seniority variant = 0.95, same title family = 0.72–0.95, different family ≤ 0.45",
            "keyword_formula": "score = 100 × Σ(importance × credit) / Σ(importance); importance = 1 + 0.35 × min(JD frequency − 1, 4); credit: exact/alias 1.0, semantic 0.75, partial 0.5, missing 0",
        },
        "meta": {
            "resume_word_count": word_count(resume_text),
            "job_word_count": word_count(job_text),
            "resume_titles": profile.get("titles", []),
            "excluded_keywords": sorted(exclusions),
            "duration_ms": duration_ms,
            "sections_present": profile.get("sections_present", []),
        },
    }
    return report


__all__ = [
    "ScoringConfigError",
    "CATEGORY_ORDER",
    "CATEGORY_LABELS",
    "validate_weights",
    "extract_job_requirements",
    "analyze_ats",
    "analyze",
    "title_similarity",
]
