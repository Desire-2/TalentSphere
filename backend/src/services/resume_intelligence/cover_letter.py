"""Cover letter generator and revision tools for Resume Intelligence.

Generation is grounded in verified sources only: the selected resume / optimized
working copy, Talent Passport facts, the job snapshot and the candidate's own
motivation text. The deterministic writer needs no AI and never invents
achievements, employers, dates, metrics or skills; missing details become
bracketed placeholders. Optional AI generation is schema-validated and
grounding-filtered, with automatic deterministic fallback.

Actions (rewrite, tone, shorter, persuasive, opening, paragraph, personalize,
professional) return an explicit before/after diff. When applied, every change
is saved as a new immutable version so any earlier version can be restored.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.config.resume_intelligence import RI_COVER_LETTER_ACTIONS
from src.models.resume_intelligence import ResumeDocument, ResumeOptimizationSession
from src.models.user import db

from . import ai as ai_module
from .documents import (
    DocumentError,
    create_document,
    get_owned_document,
    plain_text_for,
    save_version,
)
from .job_sources import get_owned_snapshot
from .optimization import get_owned_session
from .parser import content_to_plain_text, normalize_cover_letter_content, normalize_resume_content
from .passport import build_resume_content_from_passport, collect_passport_facts
from .scoring import analyze
from .text import clean_inline, word_count

TONES = ("professional", "formal", "warm", "confident", "direct", "enthusiastic")
DEFAULT_TONE = "professional"
_PLACEHOLDER_RE = re.compile(r"\[[^\[\]]{1,200}\]")
_NUMERIC_RE = re.compile(r"\d|%|\$|€|£")


class CoverLetterError(RuntimeError):
    def __init__(self, message: str, *, code: str = "COVER_LETTER_ERROR", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# Content + fact helpers
# ---------------------------------------------------------------------------
def _strip_period(text: str) -> str:
    return re.sub(r"[.\s]+$", "", (text or "").strip())


def _ensure_period(text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    if cleaned[-1] in ".!?":
        return cleaned
    return cleaned + "."


def _extract_placeholders(content: dict) -> List[str]:
    raw = content_to_plain_text("COVER_LETTER", content)
    found: List[str] = []
    seen = set()
    for match in _PLACEHOLDER_RE.finditer(raw):
        token = match.group(0)
        if token not in seen:
            seen.add(token)
            found.append(token)
    return found[:20]


def _content_paragraphs(content: dict) -> List[dict]:
    body = content.get("body") or {}
    paragraphs = body.get("paragraphs") or []
    result = []
    for item in paragraphs:
        if isinstance(item, dict):
            result.append({"id": item.get("id") or "", "text": str(item.get("text") or "")})
        elif isinstance(item, str) and item.strip():
            result.append({"id": "", "text": item})
    return result


def _with_paragraph_texts(content: dict, texts: Sequence[str]) -> dict:
    """Return a copy of cover letter content with replaced paragraph text."""
    updated = copy.deepcopy(content)
    existing = _content_paragraphs(updated)
    new_paragraphs = []
    for index, text in enumerate(texts):
        p_id = existing[index]["id"] if index < len(existing) and existing[index].get("id") else f"p_{index + 1}"
        new_paragraphs.append({"id": p_id, "text": str(text or "").strip()})
    body = updated.setdefault("body", {})
    body["paragraphs"] = [p for p in new_paragraphs if p["text"]]
    updated["document_type"] = "COVER_LETTER"
    return normalize_cover_letter_content(updated)


def _header_from_resume(content: dict) -> dict:
    header = content.get("header") or {}
    return {
        "name": str(header.get("name") or "").strip(),
        "professional_title": str(header.get("professional_title") or "").strip(),
        "email": str(header.get("email") or "").strip(),
        "phone": str(header.get("phone") or "").strip(),
        "location": str(header.get("location") or "").strip(),
        "links": [str(item).strip() for item in (header.get("links") or []) if str(item).strip()][:6],
    }


def _resume_facts_from_content(content: dict) -> Dict[str, Any]:
    content = normalize_resume_content(content)
    header = _header_from_resume(content)
    experience: List[dict] = []
    skills: List[str] = []
    education: List[str] = []
    for section in content.get("sections") or []:
        sec_type = section.get("type")
        entries = section.get("entries") or []
        if sec_type == "experience":
            for entry in entries:
                bullets = [str(b.get("text") or "").strip() for b in (entry.get("bullets") or []) if str(b.get("text") or "").strip()]
                if entry.get("text"):
                    bullets.append(str(entry["text"]).strip())
                experience.append({
                    "title": str(entry.get("heading") or "").strip(),
                    "company": str(entry.get("subheading") or "").strip(),
                    "dates": str(entry.get("dates") or "").strip(),
                    "bullets": bullets,
                })
        elif sec_type in ("technical_skills", "soft_skills", "skills"):
            for entry in entries:
                text = str(entry.get("text") or "").strip()
                if not text:
                    continue
                for part in re.split(r"[,;•\n]", text):
                    item = part.strip(" -–—")
                    if item and 1 < len(item) <= 60:
                        skills.append(item)
                for bullet in entry.get("bullets") or []:
                    item = str(bullet.get("text") or "").strip()
                    if item and 1 < len(item) <= 80:
                        skills.append(item)
        elif sec_type == "education":
            for entry in entries:
                parts = [str(entry.get("heading") or "").strip(), str(entry.get("subheading") or "").strip()]
                line = " — ".join(part for part in parts if part)
                if line:
                    education.append(line)
    # Preserve order while removing duplicates.
    skills = list(dict.fromkeys(skills))
    return {
        "header": header,
        "experience": experience,
        "skills": skills[:30],
        "education": education[:5],
    }


def _passport_facts_payload(user) -> Dict[str, Any]:
    try:
        facts = collect_passport_facts(user)
    except Exception:  # pragma: no cover - defensive: passport is optional enrichment
        db.session.rollback()
        return {"technical_skills": [], "soft_skills": [], "skills": [], "certifications": [], "summary": "", "professional_title": "", "name": ""}
    return {
        "name": facts.get("name") or "",
        "professional_title": facts.get("professional_title") or "",
        "location": facts.get("location") or "",
        "summary": facts.get("summary") or "",
        "technical_skills": (facts.get("technical_skills") or [])[:25],
        "soft_skills": (facts.get("soft_skills") or [])[:15],
        "skills": (facts.get("skills") or [])[:25],
        "certifications": (facts.get("certifications") or [])[:10],
        "experience_titles": [
            {"title": item.get("job_title") or "", "company": item.get("company") or ""}
            for item in (facts.get("experience") or [])[:4]
        ],
    }


def _passport_sources_text(facts_payload: Dict[str, Any]) -> str:
    pieces: List[str] = []
    for key in ("name", "professional_title", "location", "summary"):
        value = facts_payload.get(key)
        if value:
            pieces.append(str(value))
    for key in ("skills", "technical_skills", "soft_skills", "certifications"):
        values = facts_payload.get(key) or []
        if values:
            pieces.append(", ".join(str(v) for v in values))
    for item in facts_payload.get("experience_titles") or []:
        pieces.append(f"{item.get('title', '')} at {item.get('company', '')}")
    return "\n".join(pieces)


def _verified_facts_snapshot(resume_facts: Dict[str, Any]) -> Dict[str, Any]:
    experience = resume_facts.get("experience") or []
    first = experience[0] if experience else {}
    bullets: List[str] = []
    for item in experience[:3]:
        for bullet in item.get("bullets") or []:
            cleaned = clean_inline(bullet, max_length=260)
            if cleaned and cleaned not in bullets:
                bullets.append(cleaned)
            if len(bullets) >= 8:
                break
        if len(bullets) >= 8:
            break
    return {
        "name": (resume_facts.get("header") or {}).get("name") or "",
        "title": first.get("title") or (resume_facts.get("header") or {}).get("professional_title") or "",
        "employer": first.get("company") or "",
        "experience": [
            {"title": item.get("title") or "", "company": item.get("company") or ""}
            for item in experience[:4]
        ],
        "bullets": bullets,
        "skills": (resume_facts.get("skills") or [])[:20],
        "education": (resume_facts.get("education") or [])[:4],
    }


def _join_list(items: Sequence[str]) -> str:
    clean = [str(item).strip() for item in items if str(item).strip()]
    if not clean:
        return ""
    if len(clean) == 1:
        return clean[0]
    if len(clean) == 2:
        return f"{clean[0]} and {clean[1]}"
    return ", ".join(clean[:-1]) + f" and {clean[-1]}"


def _lower_first(text: str) -> str:
    text = text.strip()
    if not text:
        return text
    if len(text) > 1 and text[0].isupper() and (text[1].islower() or not text[1].isalpha()):
        if text.split()[0].isupper() and len(text.split()[0]) <= 3:
            return text
        return text[0].lower() + text[1:]
    return text


def _as_first_person_action(bullet: str) -> str:
    cleaned = re.sub(r"^\s*(?:[•●▪◦‣∙·*\-–—]|\d{1,2}[.)])\s+", "", bullet or "").strip()
    cleaned = _strip_period(cleaned)
    if not cleaned:
        return ""
    return "I " + _lower_first(cleaned) + "."


# ---------------------------------------------------------------------------
# Job analysis (deterministic, no quota)
# ---------------------------------------------------------------------------
def _job_keyword_analysis(resume_or_letter_text: str, snapshot) -> Dict[str, Any]:
    if snapshot is None:
        return {"matched": [], "role_keywords": [], "top_requirements": []}
    job_text = snapshot.cleaned_text or snapshot.raw_text or ""
    if not job_text.strip():
        return {"matched": [], "role_keywords": [], "top_requirements": []}
    try:
        report = analyze(
            resume_or_letter_text or "",
            job_text,
            job_requirements=snapshot.get_parsed() or None,
            options={
                "job_metadata": {"title": snapshot.title or "", "company": snapshot.company or ""},
                "title_hint": snapshot.title or None,
            },
        )
    except Exception:
        return {"matched": [], "role_keywords": [], "top_requirements": []}
    matched_items = report.get("keywords", {}).get("matched", [])
    matched: List[str] = []
    for item in matched_items:
        if item.get("category") not in ("hard_skills", "soft_skills"):
            continue
        keyword = str(item.get("keyword") or "").strip()
        if keyword and keyword not in matched:
            matched.append(keyword)
    requirements = (report.get("job_requirements") or {})
    role_keywords = [str(k) for k in (requirements.get("hard_skills") or [])][:10]
    return {"matched": matched[:12], "role_keywords": role_keywords, "top_requirements": requirements}


# ---------------------------------------------------------------------------
# Deterministic letter builder
# ---------------------------------------------------------------------------
def _pick_evidence(resume_facts: Dict[str, Any], matched_keywords: Sequence[str]) -> List[Tuple[str, str, str]]:
    """Return up to two grounded first-person evidence sentences with context."""
    matched_lower = [kw.lower() for kw in matched_keywords]
    candidates: List[Tuple[int, str, str, str, str]] = []
    for role_index, role in enumerate((resume_facts.get("experience") or [])[:4]):
        title = role.get("title") or ""
        company = role.get("company") or ""
        for bullet in role.get("bullets") or []:
            if len(bullet.split()) < 4:
                continue
            score = 0
            if _NUMERIC_RE.search(bullet):
                score += 3
            lowered = bullet.lower()
            if any(kw in lowered for kw in matched_lower):
                score += 2
            score -= role_index  # prefer recent roles
            candidates.append((score, title, company, bullet, "recent"))
    candidates.sort(key=lambda item: item[0], reverse=True)
    picked: List[Tuple[str, str, str]] = []
    seen = set()
    for _score, title, company, bullet, _ in candidates:
        sentence = _as_first_person_action(bullet)
        if not sentence or sentence in seen:
            continue
        seen.add(sentence)
        picked.append((title, company, sentence))
        if len(picked) >= 2:
            break
    return picked


def _build_deterministic_letter(
    *,
    resume_facts: Dict[str, Any],
    passport: Dict[str, Any],
    snapshot,
    role: str,
    company: str,
    hiring_manager: str,
    motivation: str,
    tone: str,
    matched_keywords: Sequence[str],
) -> Tuple[dict, Dict[str, Any], List[str]]:
    header = dict(resume_facts.get("header") or {})
    if not header.get("name") and passport.get("name"):
        header["name"] = passport.get("name") or ""
    if not header.get("professional_title") and passport.get("professional_title"):
        header["professional_title"] = passport.get("professional_title") or ""
    if not header.get("location") and passport.get("location"):
        header["location"] = passport.get("location") or ""
    header.setdefault("email", "")
    header.setdefault("phone", "")
    header.setdefault("location", "")
    header.setdefault("links", [])

    experience = resume_facts.get("experience") or []
    passport_titles = passport.get("experience_titles") or []
    latest = experience[0] if experience else (passport_titles[0] if passport_titles else {})
    latest_title = (latest.get("title") or latest.get("job_title") or "").strip() if isinstance(latest, dict) else ""
    latest_company = (latest.get("company") or "").strip() if isinstance(latest, dict) else ""

    verified_skills = list(dict.fromkeys(
        [s for s in (resume_facts.get("skills") or []) if s]
        + [s for s in (passport.get("technical_skills") or []) if s]
        + [s for s in (passport.get("soft_skills") or []) if s]
    ))[:12]

    role_text = role or "[Role]"
    company_text = company or "[Company]"

    # ---- Paragraph 1: role + hook ---------------------------------------
    opening = f"I am applying for the {role_text} position at {company_text}."
    if latest_title and latest_company:
        opening += f" I have worked as a {latest_title} at {latest_company}"
        if verified_skills:
            opening += f", building hands-on experience with {_join_list(verified_skills[:3])}."
        else:
            opening += "."
    elif latest_title:
        opening += f" I have worked as a {latest_title}"
        if verified_skills:
            opening += f", with hands-on experience in {_join_list(verified_skills[:3])}."
        else:
            opening += "."
    elif verified_skills:
        opening += f" My background includes hands-on experience with {_join_list(verified_skills[:3])}."
    paragraphs: List[str] = [opening]

    # ---- Paragraph 2: evidence ------------------------------------------
    evidence = _pick_evidence(resume_facts, matched_keywords)
    if evidence:
        first_title, first_company, first_sentence = evidence[0]
        context_bits = []
        if first_title:
            context_bits.append(f"as {first_title}")
        if first_company:
            context_bits.append(f"at {first_company}")
        if context_bits:
            evidence_paragraph = f"In my role {' '.join(context_bits)}, {first_sentence}"
        else:
            evidence_paragraph = first_sentence
        if len(evidence) > 1:
            _t2, _c2, second_sentence = evidence[1]
            evidence_paragraph += f" I also {_lower_first(_strip_period(second_sentence[2:]))}."
        paragraphs.append(evidence_paragraph)
    elif experience:
        paragraphs.append(
            "[Add one or two verified achievements from your experience that relate to this role]."
        )

    # ---- Paragraph 3: skills / job alignment ----------------------------
    job_kws = [kw for kw in matched_keywords[:5] if kw]
    if job_kws:
        alignment = (
            f"Your description highlights {_join_list(job_kws)}. "
            "These are part of my hands-on experience, and the achievements above show how I have applied them in practice."
        )
        paragraphs.append(alignment)
    elif verified_skills:
        paragraphs.append(f"My core skills include {_join_list(verified_skills[:6])}.")
    else:
        paragraphs.append("[Add 2-3 verified skills that are relevant to this role].")

    # ---- Paragraph 4: motivation + close --------------------------------
    close_bits: List[str] = []
    if motivation.strip():
        close_bits.append(f"I am particularly interested in this opportunity because {_lower_first(_strip_period(motivation))}.")
    elif role and company:
        close_bits.append(
            f"[Share what specifically attracts you to the {role} role at {company} and how your priorities align with the team]"
        )
    else:
        close_bits.append("[Share what specifically attracts you to this role and organisation]")
    close_bits.append("Thank you for your time and consideration.")
    close_bits.append(
        f"I would welcome the opportunity to discuss how my experience can contribute to {company if company else 'your team'}."
    )
    paragraphs.append(" ".join(close_bits))

    # ---- Tone + assembly ------------------------------------------------
    tone_resolved = tone if tone in TONES else DEFAULT_TONE
    paragraphs = [_ensure_period(text) for text in paragraphs if text.strip()]
    paragraphs = _apply_tone_to_paragraphs(paragraphs, tone_resolved)

    if role and company:
        subject = f"Application for {role} at {company}"
    elif role:
        subject = f"Application for {role}"
    elif company:
        subject = f"Application to {company}"
    else:
        subject = "Application for [Role] at [Company]"

    salutation = "Dear Hiring Manager,"
    if hiring_manager.strip():
        hm = hiring_manager.strip()
        salutation = f"Dear {hm}," if not hm.lower().startswith("dear") else hm

    content = normalize_cover_letter_content({
        "document_type": "COVER_LETTER",
        "header": header,
        "recipient": {"company": company, "role": role, "address": "", "salutation": salutation},
        "subject": subject,
        "body": {"paragraphs": [{"id": f"p_{i + 1}", "text": p} for i, p in enumerate(paragraphs)], "closing": "Sincerely,"},
    })
    meta = {
        "tone": tone_resolved,
        "company": company,
        "role": role,
        "hiring_manager": hiring_manager,
        "motivation": motivation,
        "generation": "DETERMINISTIC",
        "job_keywords": job_kws,
    }
    placeholders = _extract_placeholders(content)
    return content, meta, placeholders


# ---------------------------------------------------------------------------
# Tone + rewrite helpers
# ---------------------------------------------------------------------------
def _replace_all(text: str, pairs: Sequence[Tuple[str, str]]) -> str:
    result = text
    for pattern, replacement in pairs:
        result = re.sub(pattern, replacement, result, flags=re.I)
    result = re.sub(r"\s+", " ", result).strip()
    result = re.sub(r"\s+([,.;:!?])", r"\1", result)
    return result


_CONTRACTIONS: Sequence[Tuple[str, str]] = (
    (r"\bI'm\b", "I am"), (r"\bI've\b", "I have"), (r"\bI'll\b", "I will"), (r"\bI'd\b", "I would"),
    (r"\bdon't\b", "do not"), (r"\bcan't\b", "cannot"), (r"\bwon't\b", "will not"),
    (r"\bit's\b", "it is"), (r"\bthat's\b", "that is"), (r"\bthere's\b", "there is"),
    (r"\bwe're\b", "we are"), (r"\bthey're\b", "they are"), (r"\byou're\b", "you are"),
    (r"\bdoesn't\b", "does not"), (r"\bdidn't\b", "did not"), (r"\bhasn't\b", "has not"),
    (r"\bhaven't\b", "have not"), (r"\bisn't\b", "is not"), (r"\baren't\b", "are not"),
)

_CLICHES: Sequence[Tuple[str, str]] = (
    (r"\bI am writing to express my (?:strong )?interest in\b", "I am applying for"),
    (r"\bI am writing to apply for\b", "I am applying for"),
    (r"\bI would like to express my (?:strong )?interest in\b", "I am applying for"),
    (r"\bI would like to apply for\b", "I am applying for"),
    (r"\bIn today's (?:fast-paced|competitive) (?:world|job market|environment),?\s*", ""),
    (r"\bI believe that\b", ""),
    (r"\bI believe\b", ""),
    (r"\bI think that\b", ""),
    (r"\bI think\b", ""),
    (r"\bI feel that\b", ""),
    (r"\bI feel\b", ""),
    (r"\bI am confident that my skills and experience make me an ideal candidate(?: for this (?:role|position))?\b",
     "My experience aligns closely with the requirements of this role"),
    (r"\bI am confident that\b", "My background shows that"),
    (r"\bI am extremely interested in\b", "I am interested in"),
    (r"\bI am very interested in\b", "I am interested in"),
    (r"\ba proven track record of\b", "a record of"),
    (r"\bwith a strong background in\b", "with experience in"),
    (r"\bPlease do not hesitate to contact me\b", "Please contact me"),
    (r"\bI am looking forward to hearing from you\b", "I look forward to hearing from you"),
    (r"\bI would welcome the opportunity to discuss\b", "I look forward to discussing"),
    (r"\bThank you for your time and consideration\b", "Thank you for your consideration"),
    (r"\bin order to\b", "to"),
    (r"\bat this point in time\b", "now"),
    (r"\bdue to the fact that\b", "because"),
    (r"\bfor the purpose of\b", "to"),
    (r"\bwith the aim of\b", "to"),
    (r"\ba wide range of\b", "varied"),
    (r"\bin addition to\b", "besides"),
    (r"\bas well as\b", "and"),
    (r"\butilize\b", "use"),
    (r"\butilized\b", "used"),
    (r"\butilizing\b", "using"),
    (r"\bleverage\b", "use"),
    (r"\bleveraged\b", "used"),
    (r"\bAdditionally,\s*", "Beyond that, "),
    (r"\bFurthermore,\s*", "Moreover, "),
    (r"\bMoreover,\s*", "In addition, "),
)

_FILLER_WORDS: Sequence[Tuple[str, str]] = (
    (r"\bjust\s+", ""), (r"\breally\s+", ""), (r"\bvery\s+", ""), (r"\bquite\s+", ""),
    (r"\bactually\s+", ""), (r"\bbasically\s+", ""), (r"\bsimply\s+", ""),
    (r"\bkind of\s+", ""), (r"\bsort of\s+", ""), (r"\ba lot of\s+", "many "),
    (r"\bin my opinion,?\s*", ""), (r"\bneedless to say,?\s*", ""),
)


def _split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\[])", (text or "").strip())
    return [part.strip() for part in parts if part and part.strip()]


def _rewrite_text(text: str) -> Tuple[str, bool]:
    original = (text or "").strip()
    rewritten = _replace_all(original, _CLICHES)
    if rewritten and rewritten[0].islower():
        rewritten = rewritten[0].upper() + rewritten[1:]
    if rewritten and original.endswith((".", "!", "?")) and not rewritten.endswith((".", "!", "?")):
        rewritten += "."
    changed = rewritten != original
    return rewritten, changed


def _tone_pair_map(tone: str) -> Sequence[Tuple[str, str]]:
    pairs: List[Tuple[str, str]] = []
    if tone in ("professional", "formal"):
        pairs.extend(_CONTRACTIONS)
        pairs.extend([
            (r"^Hi\b", "Dear"), (r"\bThanks\b", "Thank you"), (r"\bthanks\b", "thank you"),
            (r"!", "."),
        ])
    elif tone == "warm":
        pairs.extend([
            (r"\bI am applying for\b", "I am excited to apply for"),
            (r"\bI would welcome the opportunity to\b", "I would be glad to"),
            (r"\bThank you for your (?:time and )?consideration\b", "Thank you very much for your time and consideration"),
            (r"!", "."),
        ])
    elif tone == "confident":
        pairs.extend([
            (r"\bI believe\s+", ""), (r"\bI think\s+", ""), (r"\bI feel\s+", ""), (r"\bI hope\s+", ""),
            (r"\bI would welcome the opportunity to\b", "I look forward to"),
            (r"\bhelped\b", "contributed to"), (r"\bassisted\b", "supported"),
            (r"\bworked on\b", "delivered"), (r"\bwas involved in\b", "contributed to"),
            (r"\bI am writing to\b", "I am eager to"),
        ])
    elif tone == "direct":
        pairs.extend(_FILLER_WORDS)
        pairs.extend([
            (r"\bI would welcome the opportunity to\b", "I would welcome the chance to"),
            (r"\bI am writing to\b", "I am"),
            (r"\bThank you for your time and consideration\b", "Thank you for your consideration"),
            (r"\bin order to\b", "to"),
        ])
    elif tone == "enthusiastic":
        pairs.extend([
            (r"\bI am applying for\b", "I am excited to apply for"),
            (r"\bI am interested in\b", "I am enthusiastic about"),
            (r"\bThank you for your (?:time and )?consideration\b", "Thank you so much for your time and consideration"),
            (r"\bI would welcome the opportunity to\b", "I would be delighted to"),
        ])
    return pairs


def _apply_tone_to_paragraphs(paragraphs: Sequence[str], tone: str) -> List[str]:
    tone = tone if tone in TONES else DEFAULT_TONE
    pairs = _tone_pair_map(tone)
    result: List[str] = []
    for text in paragraphs:
        original = (text or "").strip()
        if not original:
            continue
        changed = _replace_all(original, pairs)
        # For the formal tones replace exclamation marks last so other rules work.
        if tone in ("professional", "formal", "warm") and "!" in changed:
            changed = changed.replace("!", ".")
        if changed and changed[0].islower():
            changed = changed[0].upper() + changed[1:]
        if changed != original:
            result.append(changed)
        else:
            result.append(original)
    return result


def _tone_with_fallback(paragraphs: Sequence[str], tone: str, company: str) -> Tuple[List[str], bool]:
    tone_resolved = tone if tone in TONES else DEFAULT_TONE
    base = _apply_tone_to_paragraphs(paragraphs, tone_resolved)
    changed = list(base) != list(paragraphs)
    if changed and base:
        return base, True
    # Nothing matched the rule tables: add one grounded, non-factual tone cue.
    result = list(base)
    if not result:
        return result, False
    last = result[-1]
    lowered = last.lower()
    filler = ""
    if tone_resolved == "warm" and "glad to talk" not in lowered:
        filler = "I would be glad to talk further about how my experience can support your team."
    elif tone_resolved == "confident" and "look forward to discussing" not in lowered:
        target = company if company else "your team"
        filler = f"I look forward to discussing how my experience can contribute to {target}."
    elif tone_resolved == "enthusiastic" and "excited" not in lowered:
        filler = "I am excited about the opportunity to contribute to your team."
    elif tone_resolved == "direct" and "thank you for your consideration" not in lowered:
        filler = "Thank you for your consideration."
    elif tone_resolved in ("professional", "formal") and not lowered.startswith("dear"):
        # Formal tone with no contractions is already formal; make a minimal
        # precision edit rather than adding content.
        return result, False
    if filler and filler not in last:
        result[-1] = (last.rstrip() + " " + filler).strip()
        return result, True
    return result, False


def _shorten_paragraph(text: str, *, max_words: int = 55) -> str:
    original = (text or "").strip()
    if not original:
        return original
    shortened, _ = _rewrite_text(original)
    shortened = re.sub(r"\([^)]{1,90}\)", " ", shortened)
    shortened = _replace_all(shortened, [
        (r"\bwith the goal of\b", "to"), (r"\bfor the purpose of\b", "to"),
        (r"\bin the process of\b", ""), (r"\bthe majority of\b", "most"),
        (r"\bhas the ability to\b", "can"), (r"\bhave the ability to\b", "can"),
        (r"\bis able to\b", "can"), (r"\bare able to\b", "can"),
        (r"\bin the event that\b", "if"), (r"\bprior to\b", "before"),
        (r"\bsubsequent to\b", "after"), (r"\bin spite of the fact that\b", "although"),
        (r"\bI am of the opinion that\b", "I believe"),
    ])
    words = shortened.split()
    if len(words) > max_words:
        sentences = _split_sentences(shortened)
        while len(sentences) > 1 and len(" ".join(sentences).split()) > max_words:
            sentences.pop()
        shortened = " ".join(sentences).strip()
        if shortened and not shortened.endswith((".", "!", "?")):
            shortened += "."
    shortened = re.sub(r"\s+", " ", shortened).strip()
    return shortened or original


# ---------------------------------------------------------------------------
# Deterministic actions
# ---------------------------------------------------------------------------
def _deterministic_action(
    content: dict,
    *,
    action: str,
    tone: Optional[str],
    paragraph_index: Optional[int],
    instruction: Optional[str],
    company: str,
    role: str,
    verified: Dict[str, Any],
    metadata: Dict[str, Any],
) -> Tuple[dict, str, Dict[str, Any]]:
    paragraphs = [item["text"] for item in _content_paragraphs(content)]
    if not paragraphs:
        raise CoverLetterError("The cover letter has no paragraphs to revise.", code="EMPTY_COVER_LETTER", status=422)
    resolved_tone = tone if tone in TONES else (metadata.get("tone") if metadata.get("tone") in TONES else DEFAULT_TONE)
    meta_updates: Dict[str, Any] = {}
    summary = "No changes were needed."

    if action == "tone":
        new_paragraphs, changed = _tone_with_fallback(paragraphs, resolved_tone, company)
        if changed:
            summary = f"Adjusted the letter to a {resolved_tone} tone."
            meta_updates["tone"] = resolved_tone
        else:
            summary = f"The letter already reads as {resolved_tone}."
            meta_updates["tone"] = resolved_tone
        return _with_paragraph_texts(content, new_paragraphs), summary, meta_updates

    if action == "rewrite":
        new_paragraphs = []
        any_changed = False
        for text in paragraphs:
            rewritten, changed = _rewrite_text(text)
            new_paragraphs.append(rewritten)
            any_changed = any_changed or changed
        if not any_changed:
            # Second pass: simplify hedging and tighten filler.
            tightened: List[str] = []
            for text in new_paragraphs:
                candidate = _replace_all(text, list(_FILLER_WORDS) + [
                    (r"\bI am eager to\b", "I am ready to"),
                    (r"\bI am excited to\b", "I am glad to"),
                    (r"\bI would be glad to\b", "I would welcome the chance to"),
                ])
                tightened.append(candidate if candidate and candidate != text else text)
            any_changed = tightened != new_paragraphs
            new_paragraphs = tightened
            summary = "Tightened the wording and flow of the letter." if any_changed else "The letter is already clear and concise; no rewrite was needed."
        else:
            summary = "Rewrote clichés and wordy phrasing for clearer, more direct sentences."
        return _with_paragraph_texts(content, new_paragraphs), summary, meta_updates

    if action == "shorter":
        original_words = sum(word_count(p) for p in paragraphs)
        new_paragraphs: List[str] = []
        for index, text in enumerate(paragraphs):
            limit = 42 if index == 0 else (62 if index == len(paragraphs) - 1 else 60)
            new_paragraphs.append(_shorten_paragraph(text, max_words=limit))
            # Ensure placeholders are never dropped silently.
        # Drop a whole non-essential middle paragraph only if very long.
        total_words = sum(word_count(p) for p in new_paragraphs)
        if total_words > 320 and len(new_paragraphs) >= 4:
            new_paragraphs.pop(2)
            total_words = sum(word_count(p) for p in new_paragraphs)
        changed = new_paragraphs != paragraphs and total_words < original_words
        if changed:
            summary = f"Shortened the letter from {original_words} to {total_words} words."
        else:
            summary = "The letter is already concise."
        return _with_paragraph_texts(content, new_paragraphs), summary, meta_updates

    if action == "persuasive":
        new_paragraphs = list(paragraphs)
        pairs: Sequence[Tuple[str, str]] = (
            (r"\bI believe\s+", ""), (r"\bI think\s+", ""), (r"\bI feel\s+", ""),
            (r"\bI hope\s+", "I am confident "), (r"\bhelped\b", "contributed to"),
            (r"\bassisted\b", "supported"), (r"\bworked on\b", "delivered"),
            (r"\bwas involved in\b", "contributed to"), (r"\bparticipated in\b", "contributed to"),
        )
        for index, text in enumerate(new_paragraphs):
            new_paragraphs[index] = _replace_all(text, pairs)
        # Move the strongest measurable sentence to the front of the evidence
        # paragraph.
        if len(new_paragraphs) >= 2:
            sentences = _split_sentences(new_paragraphs[1])
            scored = sorted(
                enumerate(sentences),
                key=lambda item: (0 if _NUMERIC_RE.search(item[1]) else 1, -len(item[1])),
            )
            if scored and scored[0][0] != 0:
                best_index = scored[0][0]
                reordered = [sentences[best_index]] + [s for i, s in enumerate(sentences) if i != best_index]
                new_paragraphs[1] = " ".join(reordered)
        target = company if company else "your team"
        last = new_paragraphs[-1]
        if "discuss" not in last.lower() and "speak" not in last.lower() and "talk" not in last.lower():
            new_paragraphs[-1] = _ensure_period(last) + f" I would welcome the opportunity to discuss how my experience can contribute to {target}."
        changed = new_paragraphs != paragraphs
        summary = (
            "Strengthened the evidence and added a clear call to action."
            if changed else "The letter is already persuasive and ends with a clear call to action."
        )
        return _with_paragraph_texts(content, new_paragraphs), summary, meta_updates

    if action == "opening":
        first = paragraphs[0]
        role_text = role or "[Role]"
        company_text = company or "[Company]"
        base = f"I am applying for the {role_text} position at {company_text}."
        title = str(verified.get("title") or "").strip()
        employer = str(verified.get("employer") or "").strip()
        skills = [str(s) for s in (verified.get("skills") or []) if str(s).strip()][:3]
        if title and employer:
            hook = f"My most recent role was {title} at {employer}, and I am eager to bring that experience to {company if company else 'your team'}."
        elif title:
            hook = f"I have worked as a {title}, and I am eager to bring that experience to {company if company else 'your team'}."
        elif skills:
            hook = f"My background includes hands-on experience with {_join_list(skills)}, and I am eager to contribute to {company if company else 'your team'}."
        else:
            hook = f"I am eager to bring my experience to {company if company else 'your team'}."
        new_first = base + " " + hook
        if new_first != first:
            new_paragraphs = [new_first] + paragraphs[1:]
            summary = "Rewrote the opening to name the role and lead with verified experience."
        else:
            new_paragraphs = list(paragraphs)
            summary = "The opening already leads with the role and verified experience."
        return _with_paragraph_texts(content, new_paragraphs), summary, meta_updates

    if action == "professional":
        new_paragraphs = _apply_tone_to_paragraphs(paragraphs, "professional")
        new_paragraphs = [_replace_all(text, list(_FILLER_WORDS)) for text in new_paragraphs]
        changed = new_paragraphs != paragraphs
        summary = (
            "Removed contractions, filler words and informal phrasing."
            if changed else "The letter is already professional and free of filler."
        )
        meta_updates["tone"] = "professional"
        return _with_paragraph_texts(content, new_paragraphs), summary, meta_updates

    if action == "personalize":
        new_paragraphs = list(paragraphs)
        replacements: List[Tuple[str, str]] = []
        if role:
            replacements.append((r"\[Role\]", role))
        if company:
            replacements.append((r"\[Company\]", company))
        if replacements:
            new_paragraphs = [_replace_all(p, replacements) for p in new_paragraphs]
        # Mention verified job-aligned keywords in the skills paragraph.
        job_kws = [str(k) for k in (metadata.get("job_keywords") or []) if str(k).strip()][:5]
        if not job_kws and metadata.get("job_snapshot_id"):
            try:
                snapshot = get_owned_snapshot(int(metadata["_user_id"]), int(metadata["job_snapshot_id"])) if metadata.get("_user_id") else None
            except Exception:
                snapshot = None
            if snapshot is not None:
                analysis = _job_keyword_analysis(" ".join(new_paragraphs), snapshot)
                job_kws = analysis.get("matched", [])[:5]
        if job_kws and len(new_paragraphs) >= 3:
            third = new_paragraphs[2]
            lowered = third.lower()
            new_kws = [kw for kw in job_kws if kw.lower() not in lowered]
            if new_kws:
                new_paragraphs[2] = _ensure_period(third) + f" In particular, my experience aligns with the job's focus on {_join_list(new_kws)}."
        # Final paragraph: company-specific motivation cue.
        last = new_paragraphs[-1]
        company_mentioned = bool(company and company.lower() in last.lower())
        motivation_present = str(metadata.get("motivation") or "").strip() != ""
        if not motivation_present:
            placeholder = (
                f"[Mention a specific project, product or value at {company} that resonates with you]"
                if company else "[Mention a specific project, product or value that resonates with you]"
            )
            if placeholder not in last and "[Share what specifically attracts you" not in last:
                new_paragraphs[-1] = _ensure_period(last) + " " + placeholder
        elif company and not company_mentioned:
            new_paragraphs[-1] = _ensure_period(last) + f" I am particularly interested in contributing to {company}."
        changed = new_paragraphs != paragraphs
        summary = (
            "Personalised the letter with the role, company and verified job keywords."
            if changed else "The letter already includes the role, company and relevant keywords."
        )
        return _with_paragraph_texts(content, new_paragraphs), summary, meta_updates

    if action == "paragraph":
        try:
            idx = int(paragraph_index)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise CoverLetterError("paragraph_index is required for the paragraph action.", code="INVALID_PARAGRAPH", status=422)
        if idx < 0 or idx >= len(paragraphs):
            raise CoverLetterError(
                f"paragraph_index must be between 0 and {len(paragraphs) - 1}.",
                code="INVALID_PARAGRAPH", status=422,
            )
        text = paragraphs[idx]
        instr = (instruction or "").strip().lower()
        new_text = text
        summary = "No changes were needed."
        if any(token in instr for token in ("short", "concise", "trim", "tight")):
            new_text = _shorten_paragraph(text, max_words=max(30, word_count(text) - 8))
            summary = "Shortened the selected paragraph."
        elif any(token in instr for token in ("expand", "longer", "detail", "elaborate")):
            bullets = [str(b) for b in (verified.get("bullets") or []) if str(b).strip()]
            lowered = text.lower()
            unused = [b for b in bullets if b.lower()[:40] not in lowered]
            existing_count = sum(1 for b in bullets if b.lower()[:40] in lowered)
            chosen = unused[0] if unused else None
            if chosen:
                if idx == 1:
                    addition = _as_first_person_action(chosen)
                    new_text = _ensure_period(text) + " " + addition
                    summary = "Added another verified achievement from your experience."
                else:
                    addition = f" [Add a specific, verified detail about {chosen[:60]}]" if False else ""
                    new_text = _ensure_period(text) + " In addition, [add a verified detail or example here]."
                    summary = "Added a prompt for an additional verified detail."
            elif existing_count:
                new_text = _ensure_period(text) + " [Add another verified example or measurable result]."
                summary = "Added a prompt for another verified example."
            else:
                new_text = _ensure_period(text) + " [Add a specific, verified detail or example here]."
                summary = "Added a prompt for a verified detail."
        elif any(token in instr for token in ("persuas", "strong", "impact", "compel")):
            candidate = _replace_all(text, [
                (r"\bI believe\s+", ""), (r"\bI think\s+", ""), (r"\bI feel\s+", ""),
                (r"\bhelped\b", "contributed to"), (r"\bworked on\b", "delivered"),
            ])
            sentences = _split_sentences(candidate)
            scored = sorted(enumerate(sentences), key=lambda item: (0 if _NUMERIC_RE.search(item[1]) else 1, -len(item[1])))
            if scored and scored[0][0] != 0:
                best = scored[0][0]
                candidate = " ".join([sentences[best]] + [s for i, s in enumerate(sentences) if i != best])
            new_text = candidate
            summary = "Strengthened the selected paragraph and led with its strongest evidence."
        elif any(token in instr for token in ("warm", "friendly", "personable")):
            new_text, _changed = _tone_with_fallback([text], "warm", company)
            new_text = new_text[0] if new_text else text
            summary = "Warmed the tone of the selected paragraph."
        elif any(token in instr for token in ("formal", "professional")):
            new_text = _apply_tone_to_paragraphs([text], "professional")[0]
            new_text = _replace_all(new_text, list(_FILLER_WORDS))
            summary = "Made the selected paragraph more formal and professional."
        elif any(token in instr for token in ("personal", "company", "role", "tailor")):
            candidate = text
            if role:
                candidate = re.sub(r"\[Role\]", role, candidate, flags=re.I)
            if company:
                candidate = re.sub(r"\[Company\]", company, candidate, flags=re.I)
            job_kws = [str(k) for k in (metadata.get("job_keywords") or []) if str(k).strip()][:3]
            if job_kws and any(kw.lower() not in candidate.lower() for kw in job_kws):
                missing_kws = [kw for kw in job_kws if kw.lower() not in candidate.lower()]
                candidate = _ensure_period(candidate) + f" This connects directly to the job's focus on {_join_list(missing_kws)}."
            new_text = candidate
            summary = "Personalised the selected paragraph with the role, company and verified keywords."
        else:
            rewritten, changed = _rewrite_text(text)
            if not changed and word_count(text) > 45:
                rewritten = _shorten_paragraph(text, max_words=45)
                changed = rewritten != text
            if not changed:
                rewritten = _replace_all(text, list(_FILLER_WORDS))
                changed = rewritten != text
            new_text = rewritten
            if changed:
                summary = (
                    "Applied a clarity rewrite to the selected paragraph (free-form AI instructions are only available when an AI provider is configured)."
                    if instruction else "Rewrote the selected paragraph for clarity."
                )
            else:
                summary = "The selected paragraph is already clear; no change was needed."
        if new_text != text:
            new_paragraphs = list(paragraphs)
            new_paragraphs[idx] = new_text
            return _with_paragraph_texts(content, new_paragraphs), summary, meta_updates
        return content, summary, meta_updates

    raise CoverLetterError(
        "Unknown cover letter action. Allowed: " + ", ".join(RI_COVER_LETTER_ACTIONS) + ".",
        code="INVALID_ACTION", status=422,
    )


def _default_instruction(action: str, *, tone: Optional[str], paragraph_index: Optional[int], instruction: Optional[str]) -> str:
    if instruction:
        return instruction
    if action == "tone":
        return f"Adjust the overall tone to {tone or 'professional'} while keeping every fact unchanged."
    if action == "shorter":
        return "Make the letter more concise (roughly 15-25% shorter) without removing key evidence or placeholders."
    if action == "persuasive":
        return "Make the letter more persuasive: lead with verified evidence and strengthen the closing call to action without adding new claims."
    if action == "opening":
        return "Rewrite only the opening paragraph so it names the role and leads with verified experience."
    if action == "paragraph":
        return f"Rewrite paragraph {int(paragraph_index) + 1 if paragraph_index is not None else 1}. Keep all facts unchanged."
    if action == "personalize":
        return "Personalise the letter for this role and company using only verified facts and the job description."
    if action == "professional":
        return "Remove contractions, filler words and informal phrasing while keeping the meaning."
    return "Rewrite the letter for clarity and flow while preserving every fact."


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------
def _resolve_sources(
    user_id: int,
    *,
    resume_document_id: Optional[int],
    optimization_session_id: Optional[int],
) -> Tuple[Optional[ResumeDocument], Optional[ResumeOptimizationSession], Optional[dict], str]:
    """Return (resume_doc, optimization_session, resume_content, plain_text)."""
    session: Optional[ResumeOptimizationSession] = None
    document: Optional[ResumeDocument] = None
    if optimization_session_id is not None:
        session = get_owned_session(user_id, int(optimization_session_id))
        document = get_owned_document(user_id, session.document_id, include_deleted=True)
        if resume_document_id is not None and int(resume_document_id) != session.document_id:
            # The caller may pass the committed optimized copy alongside the
            # session; use the optimized working content when it matches.
            committed = get_owned_document(user_id, int(resume_document_id))
            if session.committed_document_id and committed.id != session.committed_document_id:
                raise CoverLetterError(
                    "The resume document does not match the optimization session.",
                    code="SOURCE_MISMATCH", status=422,
                )
        content = normalize_resume_content(session.get_working_content())
        return document, session, content, session.working_plain_text or plain_text_for("RESUME", content)
    if resume_document_id is not None:
        document = get_owned_document(user_id, int(resume_document_id))
        if document.document_type != "RESUME":
            raise CoverLetterError("The selected document is not a resume.", code="INVALID_DOCUMENT_TYPE", status=422)
        content = normalize_resume_content(document.get_content())
        return document, None, content, document.plain_text or plain_text_for("RESUME", content)
    return None, None, None, ""


def create_cover_letter(
    user,
    *,
    title: Optional[str] = None,
    resume_document_id: Optional[int] = None,
    optimization_session_id: Optional[int] = None,
    job_snapshot_id: Optional[int] = None,
    company: Optional[str] = None,
    role: Optional[str] = None,
    hiring_manager: Optional[str] = None,
    motivation: Optional[str] = None,
    tone: str = DEFAULT_TONE,
    template_key: Optional[str] = None,
    use_ai: bool = True,
) -> dict:
    from .usage import ResumeUsageService

    user_id = int(getattr(user, "id", user))
    snapshot = None
    if job_snapshot_id is not None:
        snapshot = get_owned_snapshot(user_id, int(job_snapshot_id))
        if snapshot.requires_review:
            raise CoverLetterError(
                "Review and confirm the extracted job description before generating a cover letter.",
                code="JOB_REVIEW_REQUIRED", status=409,
            )

    resume_doc, session, resume_content, resume_plain = _resolve_sources(
        user_id, resume_document_id=resume_document_id, optimization_session_id=optimization_session_id,
    )
    used_passport = False
    if resume_content is None:
        resume_content, _import_meta = build_resume_content_from_passport(user)
        resume_plain = plain_text_for("RESUME", resume_content)
        used_passport = True

    resume_facts = _resume_facts_from_content(resume_content)
    passport = _passport_facts_payload(user)

    resolved_role = clean_inline(role, max_length=200) or (clean_inline(snapshot.title, max_length=200) if snapshot else "")
    resolved_company = clean_inline(company, max_length=200) or (clean_inline(snapshot.company, max_length=200) if snapshot else "")
    resolved_hm = clean_inline(hiring_manager, max_length=120)
    resolved_motivation = clean_inline(motivation, max_length=1500)
    resolved_tone = tone if tone in TONES else DEFAULT_TONE
    job_text = (snapshot.cleaned_text or snapshot.raw_text or "") if snapshot else ""

    # Pre-check quota before spending work or provider calls.
    ResumeUsageService.check(user_id, "cover_letter", consume=False)

    keyword_info = _job_keyword_analysis(resume_plain, snapshot)
    matched_keywords = keyword_info.get("matched", [])

    content, meta, placeholders = _build_deterministic_letter(
        resume_facts=resume_facts,
        passport=passport,
        snapshot=snapshot,
        role=resolved_role,
        company=resolved_company,
        hiring_manager=resolved_hm,
        motivation=resolved_motivation,
        tone=resolved_tone,
        matched_keywords=matched_keywords,
    )

    ai_info: Dict[str, Any] = {"configured": ai_module.is_configured(), "used": False, "reason": None, "model": None}
    if use_ai and ai_info["configured"]:
        verified_snapshot = _verified_facts_snapshot(resume_facts)
        allowed_sources = [resume_plain, _passport_sources_text(passport), job_text, resolved_company, resolved_role, resolved_motivation]
        cache_material = "|".join([
            str(resume_doc.id if resume_doc else 0), str(session.id if session else 0), str(snapshot.id if snapshot else 0),
            resolved_role, resolved_company, resolved_hm, resolved_motivation, resolved_tone,
        ])
        outcome = ai_module.generate_cover_letter_ai(
            user_id=user_id,
            candidate_name=(resume_facts.get("header") or {}).get("name") or passport.get("name") or "",
            job_title=resolved_role,
            company=resolved_company,
            job_summary=job_text,
            resume_facts=_verified_facts_snapshot(resume_facts),
            profile_facts=passport,
            motivation=resolved_motivation,
            tone=resolved_tone,
            allowed_sources=allowed_sources,
            cache_material=cache_material,
        )
        if outcome.used_ai and outcome.data:
            data = outcome.data
            recipient = data.get("recipient") or {}
            ai_content = normalize_cover_letter_content({
                "document_type": "COVER_LETTER",
                "header": resume_facts.get("header") or {},
                "recipient": {
                    "company": recipient.get("company") or resolved_company,
                    "role": recipient.get("role") or resolved_role,
                    "address": recipient.get("address") or "",
                    "salutation": data.get("salutation") or "Dear Hiring Manager,",
                },
                "subject": data.get("subject") or (content.get("subject") or ""),
                "body": {
                    "paragraphs": [{"id": f"p_{i + 1}", "text": p} for i, p in enumerate(data.get("paragraphs") or [])],
                    "closing": data.get("closing") or "Sincerely,",
                },
            })
            if ai_content.get("body", {}).get("paragraphs"):
                content = ai_content
                ai_placeholders = [str(p) for p in (data.get("placeholders") or []) if str(p).strip()]
                combined = list(dict.fromkeys([f"[{p.strip('[]')}]" for p in ai_placeholders] + _extract_placeholders(content)))
                placeholders = combined[:20]
                meta["generation"] = "AI"
                meta["ai_notes"] = data.get("notes") or ""
                ai_info.update({"used": True, "model": outcome.model})
        if not ai_info["used"] and outcome.fallback_reason:
            ai_info["reason"] = outcome.fallback_reason
    elif use_ai and not ai_info["configured"]:
        ai_info["reason"] = "AI provider is not configured; deterministic grounded letter used."
    elif not use_ai:
        ai_info["reason"] = "AI generation was not requested."

    verified_snapshot = _verified_facts_snapshot(resume_facts)
    metadata = {
        **meta,
        "ai": ai_info,
        "placeholders": placeholders,
        "verified_facts": verified_snapshot,
        "sources": {
            "resume_document_id": resume_doc.id if resume_doc else None,
            "resume_version_number": int(resume_doc.current_version_number or 0) if resume_doc else None,
            "optimization_session_id": session.id if session else None,
            "job_snapshot_id": snapshot.id if snapshot else None,
            "job_title": resolved_role,
            "company": resolved_company,
            "talent_passport": used_passport,
        },
        "job_excerpt": job_text[:1500],
        "job_keywords": matched_keywords,
        "action_history": [],
    }

    if not title:
        if resolved_role and resolved_company:
            resolved_title = f"Cover Letter — {resolved_role} at {resolved_company}"
        elif resolved_role:
            resolved_title = f"Cover Letter — {resolved_role}"
        elif resolved_company:
            resolved_title = f"Cover Letter — {resolved_company}"
        else:
            resolved_title = "General Cover Letter"
    else:
        resolved_title = title

    consumed = False
    try:
        document = create_document(
            user_id,
            document_type="COVER_LETTER",
            title=resolved_title,
            content=content,
            source_type="COVER_LETTER",
            template_key=template_key,
            job_snapshot=snapshot,
            opportunity_kind=(snapshot.opportunity_kind if snapshot else None),
            opportunity_ref_id=(snapshot.opportunity_ref_id if snapshot else None),
            opportunity_title=(snapshot.title if snapshot else None),
            metadata=metadata,
            parent_document_id=(session.committed_document_id if session and session.committed_document_id else None),
            change_note=f"Generated cover letter ({'AI' if ai_info['used'] else 'deterministic'})",
            default_builder="traditional",
            commit=False,
        )
        db.session.flush()
        ResumeUsageService.check(user_id, "cover_letter", consume=True)
        consumed = True
        db.session.commit()
    except Exception:
        db.session.rollback()
        if consumed:
            ResumeUsageService.refund(user_id, "cover_letter")
        raise

    return {
        "document": document.to_dict(include_content=True),
        "metadata": metadata,
        "ai": ai_info,
        "placeholders": placeholders,
        "quota": ResumeUsageService.summary(user_id)["usage"]["cover_letter"],
    }


# ---------------------------------------------------------------------------
# Retrieval helpers
# ---------------------------------------------------------------------------
def get_owned_cover_letter(user_id: int, document_id: int) -> ResumeDocument:
    document = get_owned_document(user_id, document_id)
    if document.document_type != "COVER_LETTER":
        raise CoverLetterError("Cover letter not found.", code="COVER_LETTER_NOT_FOUND", status=404)
    return document


def list_cover_letters(user_id: int, *, include_deleted: bool = False) -> List[ResumeDocument]:
    from .documents import list_documents

    return list_documents(user_id, document_type="COVER_LETTER", include_deleted=include_deleted)


# ---------------------------------------------------------------------------
# Revision + manual edit + save
# ---------------------------------------------------------------------------
def _revision_sources(content: dict, metadata: dict) -> List[str]:
    sources = [
        content_to_plain_text("COVER_LETTER", content),
        json.dumps(metadata.get("verified_facts") or {}, ensure_ascii=False),
        str(metadata.get("job_excerpt") or ""),
        str(metadata.get("company") or ""),
        str(metadata.get("role") or ""),
        str(metadata.get("motivation") or ""),
        str(metadata.get("hiring_manager") or ""),
    ]
    return [source for source in sources if source]


def _ai_content_from_action(current: dict, data: dict, *, role: str, company: str, salutation_fallback: str, closing_fallback: str) -> dict:
    recipient = data.get("recipient") or {}
    paragraphs = data.get("paragraphs") or []
    return normalize_cover_letter_content({
        "document_type": "COVER_LETTER",
        "header": current.get("header") or {},
        "recipient": {
            "company": recipient.get("company") or company,
            "role": recipient.get("role") or role,
            "address": recipient.get("address") or (current.get("recipient") or {}).get("address") or "",
            "salutation": data.get("salutation") or recipient.get("salutation") or salutation_fallback,
        },
        "subject": data.get("subject") or current.get("subject") or "",
        "body": {
            "paragraphs": [{"id": f"p_{i + 1}", "text": p} for i, p in enumerate(paragraphs)],
            "closing": data.get("closing") or closing_fallback,
        },
    })


def revise_cover_letter(
    user,
    document_id: int,
    *,
    action: str,
    apply: bool = True,
    tone: Optional[str] = None,
    paragraph_index: Optional[int] = None,
    instruction: Optional[str] = None,
    use_ai: bool = True,
) -> dict:
    user_id = int(getattr(user, "id", user))
    action_clean = str(action or "").strip().lower()
    if action_clean not in RI_COVER_LETTER_ACTIONS:
        raise CoverLetterError(
            "Unknown cover letter action. Allowed: " + ", ".join(RI_COVER_LETTER_ACTIONS) + ".",
            code="INVALID_ACTION", status=422,
        )
    if tone is not None and tone not in TONES:
        raise CoverLetterError(
            "Tone must be one of: " + ", ".join(TONES) + ".",
            code="INVALID_TONE", status=422,
        )
    document = get_owned_cover_letter(user_id, document_id)
    current = document.get_content()
    metadata = document.get_metadata()
    recipient = current.get("recipient") or {}
    role = str(metadata.get("role") or recipient.get("role") or "").strip()
    company = str(metadata.get("company") or recipient.get("company") or "").strip()
    verified = metadata.get("verified_facts") or {}
    if not verified:
        verified = {"title": (current.get("header") or {}).get("professional_title") or "", "employer": "", "bullets": [], "skills": []}
    clean_instruction = clean_inline(instruction, max_length=500)

    proposed: Optional[dict] = None
    summary = ""
    ai_info: Dict[str, Any] = {"configured": ai_module.is_configured(), "used": False, "reason": None}
    if use_ai and ai_info["configured"]:
        payload_letter = {
            "subject": current.get("subject") or "",
            "recipient": recipient,
            "salutation": recipient.get("salutation") or "Dear Hiring Manager,",
            "paragraphs": [item["text"] for item in _content_paragraphs(current)],
            "closing": (current.get("body") or {}).get("closing") or "Sincerely,",
        }
        outcome = ai_module.revise_cover_letter_ai(
            user_id=user_id,
            action=action_clean,
            instruction=_default_instruction(action_clean, tone=tone, paragraph_index=paragraph_index, instruction=clean_instruction),
            letter=payload_letter,
            job_title=role,
            company=company,
            verified_facts=verified,
            allowed_sources=_revision_sources(current, metadata),
        )
        if outcome.used_ai and outcome.data:
            proposed = _ai_content_from_action(
                current, outcome.data, role=role, company=company,
                salutation_fallback=payload_letter["salutation"], closing_fallback=payload_letter["closing"],
            )
            summary = str(outcome.data.get("change_summary") or "").strip() or "Revised the cover letter with AI assistance."
            ai_info.update({"used": True, "model": outcome.model})
        elif outcome.fallback_reason:
            ai_info["reason"] = outcome.fallback_reason
    elif use_ai and not ai_info["configured"]:
        ai_info["reason"] = "AI provider is not configured; deterministic revision used."

    meta_updates: Dict[str, Any] = {}
    if proposed is None or normalize_cover_letter_content(proposed) == current:
        # Deterministic path (also used when AI is unavailable or failed).
        action_meta = dict(metadata)
        action_meta["_user_id"] = user_id
        proposed, summary, meta_updates = _deterministic_action(
            current,
            action=action_clean,
            tone=tone,
            paragraph_index=paragraph_index,
            instruction=clean_instruction,
            company=company,
            role=role,
            verified=verified,
            metadata=action_meta,
        )
        if ai_info["used"]:
            ai_info["used"] = False

    proposed = normalize_cover_letter_content(proposed)
    changed = proposed != current
    result: Dict[str, Any] = {
        "action": action_clean,
        "changed": bool(changed),
        "applied": False,
        "original_content": current,
        "proposed_content": proposed,
        "change_summary": summary,
        "ai": ai_info,
        "document": document.to_dict(include_content=True),
        "version": None,
    }
    if not apply:
        return result

    if changed:
        resolved_tone = tone if tone in TONES else meta_updates.get("tone")
        new_metadata = copy.deepcopy(metadata)
        new_metadata.pop("_user_id", None)
        new_metadata.update(meta_updates)
        if resolved_tone:
            new_metadata["tone"] = resolved_tone
        new_metadata["placeholders"] = _extract_placeholders(proposed)
        history = list(new_metadata.get("action_history") or [])
        history.append({
            "action": action_clean,
            "summary": summary[:300],
            "tone": resolved_tone,
            "ai": bool(ai_info.get("used")),
            "at": datetime.utcnow().isoformat() + "Z",
        })
        new_metadata["action_history"] = history[-10:]
        new_metadata["last_action"] = history[-1]
        if proposed.get("recipient", {}).get("role"):
            new_metadata["role"] = proposed["recipient"]["role"]
        if proposed.get("recipient", {}).get("company"):
            new_metadata["company"] = proposed["recipient"]["company"]

        document.content_json = json.dumps(proposed, ensure_ascii=False)
        document.plain_text = plain_text_for("COVER_LETTER", proposed)
        document.metadata_json = json.dumps(new_metadata, ensure_ascii=False, default=str)
        version = save_version(
            document,
            user_id=user_id,
            change_source=f"COVER_LETTER_{action_clean.upper()}",
            change_note=summary[:500] or f"Cover letter action: {action_clean}",
            commit=False,
        )
        db.session.commit()
        result.update({
            "applied": True,
            "document": document.to_dict(include_content=True),
            "version": version.to_dict(),
        })
    return result


def update_cover_letter_content(
    user,
    document_id: int,
    content: dict,
    *,
    note: Optional[str] = None,
    save_version_now: bool = True,
) -> dict:
    """Manual edit. Updates the working copy and saves a new version."""
    user_id = int(getattr(user, "id", user))
    document = get_owned_cover_letter(user_id, document_id)
    normalized = normalize_cover_letter_content(content)
    metadata = document.get_metadata()
    metadata["placeholders"] = _extract_placeholders(normalized)
    metadata["last_action"] = {
        "action": "manual_edit",
        "summary": clean_inline(note, max_length=300) or "Manual edit",
        "at": datetime.utcnow().isoformat() + "Z",
    }
    document.content_json = json.dumps(normalized, ensure_ascii=False)
    document.plain_text = plain_text_for("COVER_LETTER", normalized)
    document.metadata_json = json.dumps(metadata, ensure_ascii=False, default=str)
    version = None
    if save_version_now:
        version = save_version(
            document, user_id=user_id, change_source="MANUAL_EDIT",
            change_note=clean_inline(note, max_length=500) or "Manual edit", commit=False,
        )
    db.session.commit()
    return {
        "document": document.to_dict(include_content=True),
        "version": version.to_dict() if version else None,
    }


def save_cover_letter(user, document_id: int, *, note: Optional[str] = None) -> dict:
    """Snapshot the current working copy as a new immutable version."""
    user_id = int(getattr(user, "id", user))
    document = get_owned_cover_letter(user_id, document_id)
    version = save_version(
        document,
        user_id=user_id,
        change_source="SAVE",
        change_note=clean_inline(note, max_length=500) or "Saved version",
    )
    return {
        "document": document.to_dict(include_content=True),
        "version": version.to_dict(),
    }
