"""Reviewable optimization studio: deterministic suggestions + optional AI enrichment.

Design invariants:
- The source document is never modified. A session keeps an immutable copy of
  the original content and works on a separate copy.
- Every suggestion is an explicit accept/reject/restore decision with a
  five-part explanation (what / why / where / improve / correction).
- Accepting/rejecting/manual edits/recalculation are purely deterministic and
  never consume AI quota. AI enrichment is optional, schema-validated and
  grounding-filtered.
- Placeholders such as ``[Add measurable result]`` are allowed, but scoring
  ignores bracketed text so a placeholder can never invent a skill or metric.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src.config.resume_intelligence import RI_DISCLAIMER, RI_OPTIMIZATION_ACTIONS
from src.models.resume_intelligence import (
    ResumeDocument,
    ResumeJobSnapshot,
    ResumeOptimizationProposal,
    ResumeOptimizationSession,
)
from src.models.user import db

from . import ai as ai_module
from .documents import (
    DocumentError,
    create_document,
    get_owned_document,
    plain_text_for,
    save_version,
    update_document_content,
)
from .job_sources import get_owned_snapshot
from .matching import MatchReportError, analyze_pair, ats_diagnostics_for_document
from .parser import content_to_plain_text, new_id, normalize_resume_content
from .scoring import (
    ScoringConfigError,
    analyze,
    normalize_exclusions,
    validate_weights,
)
from .taxonomy import FILLER_PHRASES, NEGATIVE_PHRASES
from .text import clean_inline, normalize_phrase, word_count
from .usage import ResumeEntitlementError, ResumeUsageService


class OptimizationError(RuntimeError):
    def __init__(self, message: str, *, code: str = "OPTIMIZATION_ERROR", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------
def get_owned_session(user_id: int, session_id: int) -> ResumeOptimizationSession:
    session = ResumeOptimizationSession.query.filter_by(id=session_id, user_id=user_id).first()
    if not session:
        raise OptimizationError("Optimization session not found.", code="SESSION_NOT_FOUND", status=404)
    return session


def get_owned_proposal(session: ResumeOptimizationSession, proposal_id: int) -> ResumeOptimizationProposal:
    proposal = ResumeOptimizationProposal.query.filter_by(id=proposal_id, session_id=session.id).first()
    if not proposal:
        raise OptimizationError("Suggestion not found.", code="PROPOSAL_NOT_FOUND", status=404)
    return proposal


def _builder_ats_diagnostics() -> dict:
    return {
        "file_type": "builder",
        "multi_column": False,
        "tables": 0,
        "images": 0,
        "text_boxes": False,
        "header_footer_contact": False,
    }


def _analyze_content(
    session: ResumeOptimizationSession,
    content: dict,
    *,
    weights: Optional[dict] = None,
    exclude_keywords: Optional[Iterable[str]] = None,
) -> Tuple[str, dict]:
    snapshot = session.job_snapshot
    if snapshot is None:
        snapshot = ResumeJobSnapshot.query.filter_by(id=session.job_snapshot_id, user_id=session.user_id).first()
    if snapshot is None:
        raise OptimizationError("The linked job snapshot no longer exists.", code="JOB_SNAPSHOT_NOT_FOUND", status=409)
    if snapshot.requires_review:
        raise OptimizationError(
            "Review and confirm the extracted job description before optimising.",
            code="JOB_REVIEW_REQUIRED", status=409,
        )
    plain = plain_text_for("RESUME", content)
    job_text = snapshot.cleaned_text or snapshot.raw_text or ""
    options = {
        "job_metadata": {
            "title": snapshot.title or "",
            "company": snapshot.company or "",
            "location": snapshot.location or "",
        },
        "title_hint": snapshot.title or None,
    }
    resolved_weights = weights if weights is not None else (session.get_weights() or None)
    resolved_exclusions = (
        exclude_keywords if exclude_keywords is not None else (session.get_excluded() or None)
    )
    try:
        report = analyze(
            plain,
            job_text,
            job_requirements=snapshot.get_parsed() or None,
            resume_content=content,
            weights=resolved_weights,
            exclude_keywords=resolved_exclusions,
            ats_diagnostics=_builder_ats_diagnostics(),
            options=options,
        )
    except ScoringConfigError as exc:
        raise OptimizationError(str(exc), code="INVALID_SCORING_CONFIG", status=422) from exc
    report["disclaimer"] = RI_DISCLAIMER
    return plain, report


def _recalculate(session: ResumeOptimizationSession) -> dict:
    content = session.get_working_content()
    plain, report = _analyze_content(session, content)
    session.working_plain_text = plain
    session.after_score = float(report["score"]["overall"])
    session.after_report_json = json.dumps(report, ensure_ascii=False, default=str)
    return report


def session_payload(session: ResumeOptimizationSession, *, include_proposals: bool = True) -> dict:
    data = session.to_dict(include_content=True)
    data["disclaimer"] = RI_DISCLAIMER
    data["source_document_id"] = session.document_id
    data["source_document_title"] = session.document.title if session.document else None
    if include_proposals:
        proposals = (
            ResumeOptimizationProposal.query.filter_by(session_id=session.id)
            .order_by(ResumeOptimizationProposal.id.asc())
            .all()
        )
        data["proposals"] = [proposal.to_dict() for proposal in proposals]
    return data


def create_session(
    user_id: int,
    *,
    document_id: int,
    job_snapshot_id: int,
    match_report_id: Optional[int] = None,
    weights: Optional[dict] = None,
    exclude_keywords: Optional[Iterable[str]] = None,
) -> Tuple[ResumeOptimizationSession, dict]:
    document = get_owned_document(user_id, document_id)
    if document.document_type != "RESUME":
        raise OptimizationError("Only resume documents can be optimised.", code="INVALID_DOCUMENT_TYPE", status=422)
    snapshot = get_owned_snapshot(user_id, job_snapshot_id)
    if snapshot.requires_review:
        raise OptimizationError(
            "Review and confirm the extracted job description before optimising.",
            code="JOB_REVIEW_REQUIRED", status=409,
        )
    linked_report_id = None
    if match_report_id is not None:
        from src.models.resume_intelligence import ResumeMatchReport

        report_row = ResumeMatchReport.query.filter_by(id=match_report_id, user_id=user_id).first()
        if not report_row:
            raise OptimizationError("Match report not found.", code="REPORT_NOT_FOUND", status=404)
        if report_row.document_id != document.id or report_row.job_snapshot_id != snapshot.id:
            raise OptimizationError(
                "The match report belongs to a different resume or job.",
                code="REPORT_MISMATCH", status=422,
            )
        linked_report_id = report_row.id

    original_content = normalize_resume_content(document.get_content())
    original_plain = document.plain_text or plain_text_for("RESUME", original_content)
    before = analyze_pair(
        document, snapshot, weights=weights, exclude_keywords=exclude_keywords,
    )
    normalized_weights = before.get("weights") or {}
    exclusions = sorted(normalize_exclusions(exclude_keywords if exclude_keywords is not None else None))

    session = ResumeOptimizationSession(
        user_id=user_id,
        document_id=document.id,
        job_snapshot_id=snapshot.id,
        match_report_id=linked_report_id,
        status="ACTIVE",
        weights_json=json.dumps(normalized_weights, ensure_ascii=False),
        exclude_keywords_json=json.dumps(exclusions, ensure_ascii=False),
        original_content_json=json.dumps(original_content, ensure_ascii=False),
        original_plain_text=original_plain,
        working_content_json=json.dumps(original_content, ensure_ascii=False),
        working_plain_text=original_plain,
        before_score=float(before["score"]["overall"]),
        after_score=float(before["score"]["overall"]),
        before_report_json=json.dumps(before, ensure_ascii=False, default=str),
        after_report_json=json.dumps(before, ensure_ascii=False, default=str),
        working_revision=0,
        manual_edit_count=0,
    )
    db.session.add(session)
    db.session.commit()
    return session, before


# ---------------------------------------------------------------------------
# Content patch primitives
# ---------------------------------------------------------------------------
_HEADER_FIELDS = ("professional_title", "name", "email", "phone", "location")
_ENTRY_FIELDS = ("heading", "subheading", "dates", "location", "text")


def _find_section(content: dict, section_id: str) -> Tuple[int, Optional[dict]]:
    for index, section in enumerate(content.get("sections") or []):
        if section.get("id") == section_id:
            return index, section
    return -1, None


def _find_entry(section: dict, entry_id: str) -> Tuple[int, Optional[dict]]:
    for index, entry in enumerate(section.get("entries") or []):
        if entry.get("id") == entry_id:
            return index, entry
    return -1, None


def _find_bullet(entry: dict, bullet_id: str) -> Tuple[int, Optional[dict]]:
    for index, bullet in enumerate(entry.get("bullets") or []):
        if bullet.get("id") == bullet_id:
            return index, bullet
    return -1, None


def apply_patch_to_content(content: dict, target: dict, proposed_text: str) -> dict:
    """Apply one suggestion to content in place and return an undo patch."""
    if not isinstance(target, dict):
        raise OptimizationError("Invalid suggestion target.", code="INVALID_TARGET", status=422)
    kind = target.get("kind")
    proposed_text = str(proposed_text if proposed_text is not None else "")
    if kind == "header_field":
        field = target.get("field")
        if field not in _HEADER_FIELDS:
            raise OptimizationError("Invalid header field.", code="INVALID_TARGET", status=422)
        header = content.setdefault("header", {})
        before = header.get(field, "")
        header[field] = proposed_text
        return {"kind": kind, "field": field, "before": before}
    if kind == "add_section":
        section_type = str(target.get("section_type") or "custom")[:40]
        title = clean_inline(target.get("title"), max_length=120) or "New Section"
        section = {
            "id": new_id("s"),
            "type": section_type,
            "title": title,
            "entries": [{
                "id": new_id("e"),
                "heading": clean_inline(target.get("heading"), max_length=200),
                "subheading": clean_inline(target.get("subheading"), max_length=200),
                "dates": clean_inline(target.get("dates"), max_length=120),
                "location": "",
                "text": proposed_text,
                "bullets": [],
            }],
        }
        content.setdefault("sections", []).append(section)
        return {"kind": kind, "section_id": section["id"]}
    if kind == "section_text":
        section_id = target.get("section_id")
        section = None
        if section_id:
            _index, section = _find_section(content, section_id)
        if section is None:
            wanted_type = str(target.get("section_type") or "").strip().lower()
            wanted_title = normalize_phrase(target.get("section_title") or target.get("title"))
            for candidate in content.get("sections") or []:
                ctype = str(candidate.get("type") or "").strip().lower()
                ctitle = normalize_phrase(candidate.get("title"))
                if section_id and candidate.get("id") == section_id:
                    section = candidate
                    break
                if wanted_type and ctype == wanted_type:
                    section = candidate
                    break
                if wanted_title and ctitle == wanted_title:
                    section = candidate
                    break
        if section is None:
            # create a section when targeting by type/title for manual edits
            wanted_type = str(target.get("section_type") or "custom").strip().lower() or "custom"
            title = clean_inline(target.get("section_title") or target.get("title") or wanted_type.replace('_', ' ').title(), max_length=120)
            section = {"id": new_id("s"), "type": wanted_type, "title": title, "entries": []}
            content.setdefault("sections", []).append(section)
        section_id = section.get("id")
        entries = section.setdefault("entries", [])
        if entries:
            entry = entries[0]
            before = entry.get("text", "")
            entry["text"] = proposed_text
            entry["bullets"] = []
            return {"kind": kind, "section_id": section_id, "mode": "updated_first", "entry_id": entry.get("id"), "before": before}
        entry = {
            "id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "",
            "text": proposed_text, "bullets": [],
        }
        entries.append(entry)
        return {"kind": kind, "section_id": section_id, "mode": "created_entry", "entry_id": entry["id"]}
    if kind in ("entry_text", "entry_field"):
        section_id = target.get("section_id")
        entry_id = target.get("entry_id")
        _si, section = _find_section(content, section_id)
        if section is None:
            raise OptimizationError("The target section no longer exists.", code="PROPOSAL_TARGET_MISSING", status=409)
        _ei, entry = _find_entry(section, entry_id)
        if entry is None:
            raise OptimizationError("The target entry no longer exists.", code="PROPOSAL_TARGET_MISSING", status=409)
        field = "text" if kind == "entry_text" else target.get("field")
        if field not in _ENTRY_FIELDS:
            raise OptimizationError("Invalid entry field.", code="INVALID_TARGET", status=422)
        before = entry.get(field, "")
        entry[field] = proposed_text
        return {"kind": kind, "section_id": section_id, "entry_id": entry_id, "field": field, "before": before}
    if kind == "bullet":
        section_id = target.get("section_id")
        entry_id = target.get("entry_id")
        bullet_id = target.get("bullet_id")
        _si, section = _find_section(content, section_id)
        entry = _find_entry(section, entry_id)[1] if section else None
        bullet = _find_bullet(entry, bullet_id)[1] if entry else None
        if section is None or entry is None or bullet is None:
            raise OptimizationError("The target bullet no longer exists.", code="PROPOSAL_TARGET_MISSING", status=409)
        before = bullet.get("text", "")
        bullet["text"] = proposed_text
        return {"kind": kind, "section_id": section_id, "entry_id": entry_id, "bullet_id": bullet_id, "before": before}
    if kind == "add_bullet":
        section_id = target.get("section_id")
        entry_id = target.get("entry_id")
        _si, section = _find_section(content, section_id)
        entry = _find_entry(section, entry_id)[1] if section else None
        if section is None or entry is None:
            raise OptimizationError("The target entry no longer exists.", code="PROPOSAL_TARGET_MISSING", status=409)
        bullet = {"id": new_id("b"), "text": proposed_text}
        entry.setdefault("bullets", []).append(bullet)
        return {"kind": kind, "section_id": section_id, "entry_id": entry_id, "added_bullet_id": bullet["id"]}
    raise OptimizationError("Unsupported suggestion target.", code="INVALID_TARGET", status=422)


def revert_patch_from_content(content: dict, patch: dict) -> None:
    """Undo a patch previously produced by :func:`apply_patch_to_content`."""
    if not isinstance(patch, dict) or not patch.get("kind"):
        raise OptimizationError("No applied change is recorded for this suggestion.", code="NOTHING_TO_REVERT", status=409)
    kind = patch["kind"]
    if kind == "header_field":
        content.setdefault("header", {})[patch["field"]] = patch.get("before", "")
        return
    if kind == "add_section":
        sections = content.get("sections") or []
        content["sections"] = [section for section in sections if section.get("id") != patch.get("section_id")]
        return
    if kind == "section_text":
        _si, section = _find_section(content, patch.get("section_id"))
        if section is None:
            raise OptimizationError("The section can no longer be restored automatically.", code="REVERT_FAILED", status=409)
        entries = section.get("entries") or []
        if patch.get("mode") == "created_entry":
            section["entries"] = [entry for entry in entries if entry.get("id") != patch.get("entry_id")]
        else:
            entry = _find_entry(section, patch.get("entry_id"))[1]
            if entry is None:
                raise OptimizationError("The entry can no longer be restored automatically.", code="REVERT_FAILED", status=409)
            entry["text"] = patch.get("before", "")
        return
    if kind in ("entry_text", "entry_field"):
        _si, section = _find_section(content, patch.get("section_id"))
        entry = _find_entry(section, patch.get("entry_id"))[1] if section else None
        if section is None or entry is None:
            raise OptimizationError("The entry can no longer be restored automatically.", code="REVERT_FAILED", status=409)
        entry[patch["field"]] = patch.get("before", "")
        return
    if kind == "bullet":
        _si, section = _find_section(content, patch.get("section_id"))
        entry = _find_entry(section, patch.get("entry_id"))[1] if section else None
        bullet = _find_bullet(entry, patch.get("bullet_id"))[1] if entry else None
        if section is None or entry is None or bullet is None:
            raise OptimizationError("The bullet can no longer be restored automatically.", code="REVERT_FAILED", status=409)
        bullet["text"] = patch.get("before", "")
        return
    if kind == "add_bullet":
        _si, section = _find_section(content, patch.get("section_id"))
        entry = _find_entry(section, patch.get("entry_id"))[1] if section else None
        if section is None or entry is None:
            raise OptimizationError("The entry can no longer be restored automatically.", code="REVERT_FAILED", status=409)
        entry["bullets"] = [b for b in (entry.get("bullets") or []) if b.get("id") != patch.get("added_bullet_id")]
        return
    raise OptimizationError("Unsupported patch kind.", code="REVERT_FAILED", status=409)


# ---------------------------------------------------------------------------
# Deterministic rewrite helpers
# ---------------------------------------------------------------------------
_GERUND_TO_PAST = {
    "managing": "Managed", "leading": "Led", "building": "Built", "developing": "Developed",
    "creating": "Created", "designing": "Designed", "implementing": "Implemented", "maintaining": "Maintained",
    "writing": "Wrote", "testing": "Tested", "deploying": "Deployed", "migrating": "Migrated",
    "improving": "Improved", "reducing": "Reduced", "increasing": "Increased", "automating": "Automated",
    "analyzing": "Analyzed", "analysing": "Analyzed", "coordinating": "Coordinated", "organizing": "Organized",
    "organising": "Organized", "planning": "Planned", "supporting": "Supported", "training": "Trained",
    "mentoring": "Mentored", "reviewing": "Reviewed", "monitoring": "Monitored", "handling": "Managed",
    "helping": "Supported", "assisting": "Assisted", "participating": "Contributed to", "using": "Used",
    "updating": "Updated", "configuring": "Configured", "documenting": "Documented", "presenting": "Presented",
    "researching": "Researched", "delivering": "Delivered", "launching": "Launched", "scaling": "Scaled",
    "optimizing": "Optimized", "optimising": "Optimized", "refactoring": "Refactored", "integrating": "Integrated",
    "leading,": "Led,", "overseeing": "Oversaw", "running": "Ran", "teaching": "Taught",
    "working": "Worked", "driving": "Drove", "owning": "Owned", "defining": "Defined",
    "establishing": "Established", "streamlining": "Streamlined", "revamping": "Revamped",
    "troubleshooting": "Resolved", "resolving": "Resolved", "facilitating": "Facilitated",
    "spearheading": "Spearheaded", "initiating": "Initiated", "introducing": "Introduced",
    "tracking": "Tracked", "reporting": "Reported", "preparing": "Prepared", "collecting": "Collected",
    "processing": "Processed", "verifying": "Verified", "auditing": "Audited", "forecasting": "Forecasted",
}

_PRONOUN_START_RE = re.compile(r"^\s*(?:I|We)\s+(?:have\s+|had\s+|was\s+|were\s+|am\s+)?(?=[A-Za-z])", re.I)
_WEAK_PREFIX_RE = re.compile(
    r"^\s*(?P<prefix>responsible for|duties included|in charge of|tasked with|worked on|worked with|"
    r"helped to|helped with|helped|assisted with|assisted in|assisted|participated in|involved in|handled)\s+(?P<rest>.+)$",
    re.I,
)


def _capitalize_first(text: str) -> str:
    text = text.strip()
    if not text:
        return text
    return text[0].upper() + text[1:]


def _replace_gerund_start(rest: str) -> Optional[str]:
    words = rest.split()
    if not words:
        return None
    first_raw = words[0]
    first_clean = first_raw.lower().strip(",.;:")
    past = _GERUND_TO_PAST.get(first_clean)
    if not past:
        return None
    remainder = " ".join(words[1:]).strip()
    # Preserve a trailing comma if it was attached to the verb.
    suffix = "," if first_raw.endswith(",") and not past.endswith(",") else ""
    return _capitalize_first(f"{past}{suffix} {remainder}".strip())


def _rewrite_weak_start(text: str) -> Optional[str]:
    match = _WEAK_PREFIX_RE.match(text.strip())
    if not match:
        return None
    prefix = match.group("prefix").lower()
    rest = match.group("rest").strip()
    if not rest:
        return None
    converted = _replace_gerund_start(rest)
    if prefix in ("responsible for", "duties included", "in charge of", "tasked with", "handled"):
        candidate = converted or _capitalize_first(f"Managed {rest}")
    elif prefix in ("worked on", "worked with"):
        candidate = converted or _capitalize_first(f"Contributed to {rest}")
    elif prefix in ("helped to", "helped with", "helped", "assisted with", "assisted in", "assisted"):
        candidate = converted or _capitalize_first(f"Supported {rest}")
    else:  # participated in / involved in
        candidate = converted or _capitalize_first(f"Contributed to {rest}")
    return candidate


def _strip_filler_phrases(text: str) -> str:
    result = text
    for phrase in sorted(FILLER_PHRASES, key=len, reverse=True):
        pattern = re.compile(r"(?:^|[\s,;]+)" + re.escape(phrase) + r"(?=$|[\s,;.!])", re.I)
        result = pattern.sub(" ", result)
    result = re.sub(r"\s+", " ", result).strip()
    result = re.sub(r"\s+([,.;:])", r"\1", result)
    result = re.sub(r"([,;])\s*([,;])+", r"\1", result)
    result = re.sub(r"^[,;\s]+", "", result)
    return result


def _professionalize_text(text: str) -> Optional[str]:
    original = (text or "").strip()
    if not original:
        return None
    candidate = original
    # Strip leading first-person framing.
    candidate = re.sub(r"^\s*I\s+am\s+(?:a|an)\s+", "", candidate, flags=re.I)
    candidate = re.sub(r"^\s*I['’]m\s+(?:a|an)\s+", "", candidate, flags=re.I)
    candidate = re.sub(r"^\s*I\s+am\s+", "", candidate, flags=re.I)
    candidate = re.sub(r"^\s*I['’]m\s+", "", candidate, flags=re.I)
    candidate = re.sub(r"^\s*I\s+have\s+", "", candidate, flags=re.I)
    candidate = _capitalize_first(candidate)
    # Rewrite a weak bullet opening (only when the whole text is one sentence
    # / bullet).
    if _WEAK_PREFIX_RE.match(candidate):
        rewritten = _rewrite_weak_start(candidate)
        if rewritten:
            candidate = rewritten
    candidate = _strip_filler_phrases(candidate)
    candidate = re.sub(r"\s+", " ", candidate).strip()
    if candidate and original[:1].isupper() and candidate[:1].islower():
        candidate = _capitalize_first(candidate)
    return candidate if candidate and candidate != original else None


def _shorten_text(text: str) -> Optional[str]:
    original = (text or "").strip()
    if not original:
        return None
    candidate = _professionalize_text(original) or original
    candidate = re.sub(r"\([^)]{1,120}\)", " ", candidate)
    replacements = (
        (r"\bin order to\b", "to"), (r"\ba variety of\b", ""), (r"\b(various|several)\s+", ""),
        (r"\bfor the purpose of\b", "to"), (r"\bwith the aim of\b", "to"),
        (r"\bas well as\b", "and"), (r"\bin addition to\b", "besides"),
        (r"\bthat are\b", ""), (r"\bwhich are\b", ""), (r"\bdue to the fact that\b", "because"),
    )
    for pattern, repl in replacements:
        candidate = re.sub(pattern, repl, candidate, flags=re.I)
    candidate = re.sub(r"\s+", " ", candidate).strip()
    words = candidate.split()
    if len(words) > 28:
        # Trim at the last natural clause boundary before 28 words.
        cut_index = None
        for index in range(min(28, len(words)) - 1, 6, -1):
            if words[index].endswith((",", ";")) or words[index].lower() in ("and", "while", "which"):
                cut_index = index
                break
        if cut_index:
            trimmed = " ".join(words[:cut_index]).rstrip(",;")
            if trimmed and len(trimmed.split()) >= 5:
                trailing_period = "." if original.endswith(".") and not trimmed.endswith(".") else ""
                candidate = trimmed + trailing_period
    if candidate == original:
        return None
    if len(candidate.split()) >= len(original.split()):
        return None
    return candidate


def _append_unique_csv(existing: str, additions: Sequence[str]) -> str:
    parts = [part.strip() for part in re.split(r"[,;\n]", existing or "") if part.strip()]
    lowered = {part.lower() for part in parts}
    for item in additions:
        cleaned = clean_inline(item, max_length=80)
        if not cleaned:
            continue
        if cleaned.lower() in lowered:
            continue
        # Skip when the exact phrase is already a token inside an entry.
        if any(cleaned.lower() == normalize_phrase(part) for part in parts):
            continue
        parts.append(cleaned)
        lowered.add(cleaned.lower())
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# Deterministic proposal generation
# ---------------------------------------------------------------------------
def _five_part(*, what: str, why: str, where: str, improve: str, correction: str) -> dict:
    return {"what": what, "why": why, "where": where, "improve": improve, "correction": correction}


def _section_label(section: dict) -> str:
    return section.get("title") or section.get("type") or "Section"


def _sections_of_type(content: dict, types: Sequence[str]) -> List[dict]:
    return [section for section in (content.get("sections") or []) if section.get("type") in types]


def _matched_keywords(report: dict, category: str) -> List[dict]:
    return [item for item in report.get("keywords", {}).get("matched", []) if item.get("category") == category]


def _missing_keywords(report: dict, category: Optional[str] = None) -> List[dict]:
    items = report.get("keywords", {}).get("missing", [])
    if category:
        items = [item for item in items if item.get("category") == category]
    return sorted(items, key=lambda item: (-float(item.get("importance") or 1.0), item.get("keyword") or ""))


def _partial_keywords(report: dict, category: Optional[str] = None) -> List[dict]:
    items = report.get("keywords", {}).get("partial", [])
    if category:
        items = [item for item in items if item.get("category") == category]
    return sorted(items, key=lambda item: (-float(item.get("importance") or 1.0), item.get("keyword") or ""))


def _build_deterministic_proposals(content: dict, report: dict, job_metadata: dict) -> List[dict]:
    """Return a list of proposal drafts (dicts matching proposal columns)."""
    drafts: List[dict] = []
    job_title = (report.get("job_requirements") or {}).get("title") or job_metadata.get("title") or ""
    company = job_metadata.get("company") or ""
    target_label = f"{job_title} at {company}" if job_title and company else (job_title or (company or "this role"))
    header = content.get("header") or {}
    title_details = (report.get("details") or {}).get("title") or {}
    ats = report.get("ats") or {}

    def add(target: dict, *, proposal_type: str, title: str, original: str, proposed: str,
            what: str, why: str, where: str, improve: str, correction: str,
            section: Optional[dict] = None, entry: Optional[dict] = None,
            keywords: Optional[Sequence[str]] = None, placeholders: Optional[Sequence[str]] = None,
            risk_level: str = "low", source: str = "DETERMINISTIC") -> None:
        proposed = str(proposed or "").strip()
        if not proposed or proposed == (original or "").strip():
            return
        drafts.append({
            "section_id": section.get("id") if section else target.get("section_id"),
            "section_title": _section_label(section) if section else (
                target.get("title") if target.get("kind") == "add_section" else None
            ),
            "entry_id": entry.get("id") if entry else target.get("entry_id"),
            "target": target,
            "proposal_type": proposal_type,
            "title": title[:255],
            "original_text": original or "",
            "proposed_text": proposed[:4000],
            "what": what[:2000],
            "why": why[:2000],
            "where": where[:1000],
            "improve": improve[:2000],
            "correction": correction[:2000],
            "keywords": list(dict.fromkeys(keywords or []))[:20],
            "placeholders": list(dict.fromkeys(placeholders or []))[:10],
            "risk_level": risk_level,
            "source": source,
        })

    # ---- 1. Headline / professional title --------------------------------
    resume_title = (header.get("professional_title") or "").strip()
    target_title = (job_title or "").strip()
    best_title = title_details.get("best_match")
    sim = float(title_details.get("similarity") or 0.0)
    gap = 0
    for candidate in title_details.get("candidates") or []:
        if candidate.get("resume_title") == best_title:
            gap = int(candidate.get("seniority_gap") or 0)
            break
    if target_title and normalize_phrase(target_title) != normalize_phrase(resume_title):
        if sim >= 0.72 and best_title:
            confidence = "high" if gap == 0 and sim >= 0.85 else "medium"
            correction = (
                "Confirm the headline accurately reflects your real level and current role."
                if gap <= 1 else
                "The seniority level differs substantially from your current headline. Only accept if it truthfully describes your experience."
            )
            add(
                {"kind": "header_field", "field": "professional_title"},
                proposal_type="tailor", title="Align headline with the target job title",
                original=resume_title, proposed=target_title,
                what=f"Change the resume headline from '{resume_title or '(empty)'}' to '{target_title}'.",
                why=f"The target title is '{target_title}' and your existing title '{best_title}' is a {confidence}-similarity match ({int(round(sim * 100))}%). A clear, aligned headline helps both ATS keyword matching and quick recruiter screening.",
                where="Resume header — professional title / headline.",
                improve="Make sure the headline matches the title you use on LinkedIn and in your application.",
                correction=correction,
                keywords=[target_title], risk_level="low" if gap == 0 else "medium",
            )
        elif not resume_title:
            add(
                {"kind": "header_field", "field": "professional_title"},
                proposal_type="add_missing", title="Add a professional headline",
                original="", proposed=target_title,
                what=f"Add the headline '{target_title}' under your name.",
                why="No professional headline was found. A headline directly supports title matching and recruiter scanning.",
                where="Resume header, directly below your name.",
                improve="Keep the headline to 2–6 words and mirror the role you are targeting.",
                correction="Only keep this headline if it accurately describes the role you are applying for and your experience.",
                keywords=[target_title], risk_level="medium",
            )

    # ---- 2. Summary ------------------------------------------------------
    summary_section = next(iter(_sections_of_type(content, ("summary",))), None)
    if summary_section and summary_section.get("entries"):
        entry = summary_section["entries"][0]
        text = (entry.get("text") or "").strip()
        if text:
            professional = _professionalize_text(text)
            if professional:
                add(
                    {"kind": "section_text", "section_id": summary_section["id"]},
                    proposal_type="professionalize", title="Remove first-person framing and filler from the summary",
                    original=text, proposed=professional,
                    what="Rewrite the summary in concise, professional resume language without first-person phrases or filler.",
                    why="Resumes read better without 'I am…' framing and empty filler phrases; recruiters scan summaries in seconds.",
                    where=f"{_section_label(summary_section)} — first paragraph.",
                    improve="Lead with your role and years of experience, then one signature achievement with a real number.",
                    correction="Check that no meaning was lost; keep only claims you can evidence in an interview.",
                    section=summary_section, entry=entry,
                )
            if word_count(text) < 12:
                placeholder = "Add years of experience and a defining achievement"
                proposed = f"{_professionalize_text(text) or text} [{placeholder}]"
                add(
                    {"kind": "section_text", "section_id": summary_section["id"]},
                    proposal_type="expand", title="Expand the thin summary",
                    original=text, proposed=proposed,
                    what="Add a prompt for the missing detail (years of experience and a key achievement).",
                    why="The summary is very short and does not yet show scope or evidence, which weakens recruiter screening.",
                    where=f"{_section_label(summary_section)} — first paragraph.",
                    improve="Replace the bracketed prompt with truthful details, e.g. your years of experience and a measurable result.",
                    correction="Bracketed text is a placeholder and is ignored by scoring until you replace it with verified facts.",
                    section=summary_section, entry=entry, placeholders=[placeholder], risk_level="medium",
                )
            # Tailor leading role phrase in the summary using target title.
            if target_title and best_title and sim >= 0.72:
                lead = re.match(r"^([A-Z][A-Za-z0-9/&+.,' -]{2,55}?)\s+(with|who|having|specializing|focused|and)\b", text)
                if lead:
                    lead_phrase = lead.group(1).strip()
                    if normalize_phrase(lead_phrase) != normalize_phrase(target_title):
                        from .scoring import title_similarity

                        comparison = title_similarity(target_title, lead_phrase)
                        if float(comparison.get("similarity") or 0.0) >= 0.72:
                            proposed = target_title + text[len(lead_phrase):]
                            add(
                                {"kind": "section_text", "section_id": summary_section["id"]},
                                proposal_type="tailor", title="Tailor the summary opening to the target role",
                                original=text, proposed=proposed,
                                what=f"Replace the opening role '{lead_phrase}' with '{target_title}'.",
                                why="The summary opening names a similar role; aligning it with the advertised title improves title and keyword relevance.",
                                where=f"{_section_label(summary_section)} — opening phrase.",
                                improve="Keep the rest of the sentence truthful and quantify your impact.",
                                correction="Only accept if the target title truthfully reflects your role and seniority.",
                                section=summary_section, entry=entry, keywords=[target_title], risk_level="medium",
                            )
    elif summary_section is None and job_title:
        placeholder_text = f"[Write a 2-3 sentence summary for the {job_title} role using only your verified experience]"
        add(
            {"kind": "add_section", "section_type": "summary", "title": "Professional Summary"},
            proposal_type="expand", title="Add a tailored professional summary",
            original="", proposed=placeholder_text,
            what="Add a Professional Summary section with a placeholder prompt.",
            why="No summary was found. A short, targeted summary gives recruiters context and creates room for role-relevant keywords you can evidence.",
            where="Top of the resume, under the header.",
            improve="Replace the placeholder with 2–3 sentences: your role, years of experience and two verified achievements.",
            correction="Bracketed text is ignored by scoring; replace it with truthful facts.",
            keywords=[job_title], placeholders=["Write a 2-3 sentence summary"], risk_level="medium",
        )

    # ---- 3. Skills -------------------------------------------------------
    skills_sections = _sections_of_type(content, ("technical_skills", "skills", "soft_skills"))
    hard_matched = _matched_keywords(report, "hard_skills")
    soft_matched = _matched_keywords(report, "soft_skills")
    hard_missing = _missing_keywords(report, "hard_skills")
    soft_missing = _missing_keywords(report, "soft_skills")
    partial_hard = _partial_keywords(report, "hard_skills")

    def _skills_target(soft: bool) -> Optional[dict]:
        if soft:
            return (
                next(iter(_sections_of_type(content, ("soft_skills",))), None)
                or next(iter(_sections_of_type(content, ("skills",))), None)
                or next(iter(_sections_of_type(content, ("technical_skills",))), None)
            )
        return (
            next(iter(_sections_of_type(content, ("technical_skills",))), None)
            or next(iter(_sections_of_type(content, ("skills",))), None)
            or next(iter(_sections_of_type(content, ("soft_skills",))), None)
        )

    def _section_text(section: dict) -> str:
        entries = section.get("entries") or []
        if not entries:
            return ""
        return " ".join(str(entry.get("text") or "") for entry in entries).strip()

    # 3a. Verified matched skills missing from the skills section.
    for soft, matched in ((False, hard_matched), (True, soft_matched)):
        section = _skills_target(soft)
        if not matched:
            continue
        additions: List[str] = []
        keywords: List[str] = []
        if section is not None:
            existing_text = _section_text(section)
            existing_norm = normalize_phrase(existing_text)
            for item in matched:
                keyword = str(item.get("keyword") or "").strip()
                matched_term = str(item.get("matched_term") or "").strip()
                if not keyword:
                    continue
                if normalize_phrase(keyword) in existing_norm:
                    continue
                if item.get("method") in ("alias", "semantic") and matched_term and normalize_phrase(matched_term) in existing_norm:
                    additions.append(f"{matched_term} ({keyword})")
                else:
                    additions.append(keyword)
                keywords.append(keyword)
            if additions:
                entry = section["entries"][0] if section.get("entries") else None
                if entry is None:
                    entry = {"id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "", "text": "", "bullets": []}
                    # handled via add_section below when section lacks entries
                    continue
                original = entry.get("text") or ""
                proposed = _append_unique_csv(original, additions[:12])
                if proposed and proposed != original:
                    add(
                        {"kind": "entry_text", "section_id": section["id"], "entry_id": entry["id"]},
                        proposal_type="tailor", title=f"Surface verified skills in {_section_label(section)}",
                        original=original, proposed=proposed,
                        what="Add skills that already appear elsewhere in your resume to the skills section using the job's exact wording.",
                        why=f"These {len(keywords)} skill(s) are already evidenced in your resume but were not listed in {_section_label(section)}: {', '.join(keywords[:8])}. Grouping them in the skills section improves keyword visibility and recruiter scanning.",
                        where=f"{_section_label(section)} section.",
                        improve="Keep only skills you can discuss confidently with concrete examples from your experience.",
                        correction="Each skill listed already appears in your resume; confirm the exact wording matches how you would describe it.",
                        section=section, entry=entry, keywords=keywords,
                    )
        else:
            # No skills section at all: create one from verified matches.
            for item in matched:
                keyword = str(item.get("keyword") or "").strip()
                if keyword:
                    additions.append(keyword)
                    keywords.append(keyword)
            if additions:
                proposed = ", ".join(dict.fromkeys(additions))[:1200]
                title = "Technical Skills" if not soft else "Soft Skills"
                sec_type = "technical_skills" if not soft else "soft_skills"
                add(
                    {"kind": "add_section", "section_type": sec_type, "title": title},
                    proposal_type="tailor", title=f"Add a {title} section with verified skills",
                    original="", proposed=proposed,
                    what=f"Create a {title} section listing skills already evidenced in your resume.",
                    why="No skills section was detected. Recruiters and ATS keyword matching rely on a clearly labelled skills section.",
                    where=f"New {title} section.",
                    improve="Order skills by relevance to this job and keep the list to the ones you can evidence.",
                    correction="All listed skills already appear in your resume; remove any you would not want to discuss in an interview.",
                    keywords=keywords,
                )

    # 3b. Missing skills: prompts only (placeholders never earn score).
    for soft, missing in ((False, hard_missing), (True, soft_missing)):
        if not missing:
            continue
        section = _skills_target(soft)
        placeholders = [f"Add if you have: {item['keyword']}" for item in missing[:3]]
        keywords = [item["keyword"] for item in missing[:3]]
        snippet = " ".join(f"[{placeholder}]" for placeholder in placeholders)
        if section is not None and section.get("entries"):
            entry = section["entries"][0]
            original = entry.get("text") or ""
            proposed = (original.rstrip() + " " if original.strip() else "") + snippet
            add(
                {"kind": "entry_text", "section_id": section["id"], "entry_id": entry["id"]},
                proposal_type="add_missing", title=f"Review missing {('soft' if soft else 'technical')} skills",
                original=original, proposed=proposed,
                what="Append bracketed prompts for job skills that are not evidenced in your resume.",
                why=f"The job mentions {', '.join(keywords)} but there is no evidence of them in your resume. Do not add a skill unless you genuinely have it.",
                where=f"{_section_label(section)} section.",
                improve="Replace a prompt with the skill and a concrete example of where you used it, or reject the suggestion.",
                correction="Bracketed placeholders are ignored by scoring and must be verified or removed before sending your resume.",
                section=section, entry=entry, keywords=keywords, placeholders=placeholders, risk_level="high",
            )
        else:
            title = "Technical Skills" if not soft else "Soft Skills"
            sec_type = "technical_skills" if not soft else "soft_skills"
            add(
                {"kind": "add_section", "section_type": sec_type, "title": title},
                proposal_type="add_missing", title=f"Add a {title} section with prompts",
                original="", proposed=snippet,
                what=f"Create a {title} section with prompts for the missing job skills.",
                why=f"No skills section exists and the job mentions {', '.join(keywords)}. Use the prompts to check whether you genuinely have these skills.",
                where=f"New {title} section.",
                improve="Replace each prompt with verified skills and evidence, or reject this suggestion.",
                correction="Bracketed placeholders are ignored by scoring; they are not claims and must be verified or removed.",
                keywords=keywords, placeholders=placeholders, risk_level="high",
            )

    # 3c. Partial matches: suggest the exact job term only when the related
    # term is already in the skills section.
    for item in partial_hard[:2]:
        section = _skills_target(False)
        if section is None or not section.get("entries"):
            continue
        entry = section["entries"][0]
        original = entry.get("text") or ""
        matched_term = str(item.get("matched_term") or "").strip()
        keyword = str(item.get("keyword") or "").strip()
        if not matched_term or not keyword:
            continue
        if normalize_phrase(keyword) in normalize_phrase(original):
            continue
        pattern = re.compile(re.escape(matched_term), re.I)
        if pattern.search(original):
            proposed = pattern.sub(f"{matched_term} ({keyword})", original, count=1)
        else:
            proposed = _append_unique_csv(original, [keyword])
        if proposed == original:
            continue
        add(
            {"kind": "entry_text", "section_id": section["id"], "entry_id": entry["id"]},
            proposal_type="tailor", title=f"Use the job's exact term for {keyword}",
            original=original, proposed=proposed,
            what=f"Show '{keyword}' alongside the related term '{matched_term}' in the skills section.",
            why=f"The job asks for '{keyword}' and your resume only shows the related term '{matched_term}'. Using the exact term helps keyword matching while keeping your real wording.",
            where=f"{_section_label(section)} section.",
            improve="Use the exact term in an experience bullet as well if that is how you actually applied the skill.",
            correction=f"Only accept if '{matched_term}' genuinely covers '{keyword}' in your work.",
            section=section, entry=entry, keywords=[keyword], risk_level="medium",
        )

    # ---- 4. Experience bullets ------------------------------------------
    experience_section = next(iter(_sections_of_type(content, ("experience",))), None)
    experience_budget = 8
    metrics_prompts = 0
    if experience_section and experience_section.get("entries"):
        for entry in experience_section["entries"][:4]:
            if not (entry.get("dates") or "").strip():
                add(
                    {"kind": "entry_field", "section_id": experience_section["id"], "entry_id": entry["id"], "field": "dates"},
                    proposal_type="add_missing", title="Add dates for this experience entry",
                    original="", proposed="[Start date] - [End date]",
                    what="Add a date range to this experience entry.",
                    why="Experience without dates cannot be counted toward the job's experience requirement and looks incomplete to recruiters.",
                    where=f"{_section_label(experience_section)} — entry '{entry.get('heading') or entry.get('subheading') or 'unnamed'}'.",
                    improve="Use a consistent format such as 'Jan 2021 - Present' or '2021 - Present'.",
                    correction="Replace the bracketed placeholders with the real dates; placeholders are ignored by scoring.",
                    section=experience_section, entry=entry,
                    placeholders=["Start date", "End date"], risk_level="medium",
                )
            bullets = entry.get("bullets") or []
            if not bullets and not (entry.get("text") or "").strip():
                add(
                    {"kind": "add_bullet", "section_id": experience_section["id"], "entry_id": entry["id"]},
                    proposal_type="add_missing", title="Add achievement bullets to this role",
                    original="", proposed="[Add 2-3 verified achievements with scope and results]",
                    what="Add a prompt for achievement bullets under this role.",
                    why="This role has no description or bullets, so it contributes little evidence to the match.",
                    where=f"{_section_label(experience_section)} — entry '{entry.get('heading') or 'unnamed'}'.",
                    improve="Replace the prompt with 2–3 bullets starting with an action verb and including real numbers where possible.",
                    correction="Bracketed text is a placeholder and is ignored by scoring until replaced with verified facts.",
                    section=experience_section, entry=entry,
                    placeholders=["Add 2-3 verified achievements with scope and results"], risk_level="medium",
                )
            for bullet in bullets:
                if experience_budget <= 0:
                    break
                text = (bullet.get("text") or "").strip()
                if not text:
                    continue
                edge = {"kind": "bullet", "section_id": experience_section["id"], "entry_id": entry["id"], "bullet_id": bullet["id"]}
                professional = _professionalize_text(text)
                used_professional = False
                if professional:
                    add(
                        edge,
                        proposal_type="professionalize", title="Strengthen the bullet opening and remove filler",
                        original=text, proposed=professional,
                        what="Rewrite the bullet in direct, professional resume language (stronger opening, no first-person or filler).",
                        why="Bullets that start with weak phrases ('responsible for', 'helped with', 'I…') or contain filler read less decisively and can trigger ATS content warnings.",
                        where=f"{_section_label(experience_section)} — bullet under '{entry.get('heading') or entry.get('subheading') or 'role'}'.",
                        improve="Add a real outcome or scope after the verb where you have the data.",
                        correction="Check that the rewritten verb accurately describes your contribution.",
                        section=experience_section, entry=entry,
                    )
                    used_professional = True
                    experience_budget -= 1
                base_for_shorten = professional or text
                if len(base_for_shorten.split()) > 28 and experience_budget > 0:
                    shortened = _shorten_text(text)
                    if shortened and shortened != text:
                        add(
                            edge,
                            proposal_type="shorten", title="Shorten the bullet to keep it scannable",
                            original=text, proposed=shortened,
                            what="Trim filler words and parentheses to make the bullet more concise.",
                            why=f"The bullet is {len(text.split())} words; concise bullets (about 28 words or fewer) are easier for recruiters and resume parsers to read.",
                            where=f"{_section_label(experience_section)} — bullet under '{entry.get('heading') or entry.get('subheading') or 'role'}'.",
                            improve="Keep the most important result and the strongest metric.",
                            correction="Verify that no important scope or achievement was dropped by the shortening.",
                            section=experience_section, entry=entry,
                        )
                        experience_budget -= 1
                if (
                    not used_professional
                    and metrics_prompts < 2
                    and not re.search(r"\d|\$|%|€|£", text)
                    and len(text.split()) >= 4
                    and text.rstrip().endswith(".")
                ):
                    placeholder = "Add measurable result"
                    add(
                        edge,
                        proposal_type="add_missing", title="Add a measurable result to this bullet",
                        original=text, proposed=f"{text} [{placeholder}]",
                        what="Append a prompt to add a truthful measurable result.",
                        why="This bullet describes work without any scale, time saved, quality improvement or other measurable outcome.",
                        where=f"{_section_label(experience_section)} — bullet under '{entry.get('heading') or entry.get('subheading') or 'role'}'.",
                        improve="Replace the prompt with real numbers you can defend, such as % improvement, users served, time saved or revenue.",
                        correction="Do not invent metrics. Bracketed text is ignored by scoring until you replace it with a verified number.",
                        section=experience_section, entry=entry,
                        placeholders=[placeholder], risk_level="medium",
                    )
                    metrics_prompts += 1

    # ---- 5. Education ----------------------------------------------------
    education_section = next(iter(_sections_of_type(content, ("education",))), None)
    if education_section is None:
        add(
            {"kind": "add_section", "section_type": "education", "title": "Education"},
            proposal_type="add_missing", title="Add an Education section",
            original="", proposed="[Add your degree, institution and graduation year]",
            what="Create an Education section with a prompt.",
            why="No education section was detected. Many roles and ATS filters expect one, especially when the job description mentions a degree.",
            where="After Work Experience.",
            improve="Add your degree or diploma, institution, field of study and graduation year.",
            correction="Bracketed text is a placeholder and is ignored by scoring until replaced with verified details.",
            placeholders=["Add your degree, institution and graduation year"], risk_level="medium",
        )

    # ---- 6. Contact details ---------------------------------------------
    contact_placeholders = (
        ("email", "[Add a professional email address]", "email"),
        ("phone", "[Add phone number with country code]", "phone"),
        ("location", "[Add city, country]", "location"),
    )
    for field, placeholder, label in contact_placeholders:
        if not (header.get(field) or "").strip():
            add(
                {"kind": "header_field", "field": field},
                proposal_type="add_missing", title=f"Add your {label} to the header",
                original="", proposed=placeholder,
                what=f"Add a placeholder for your {label} in the resume header.",
                why=f"No {label} was found in the resume. Recruiters need a way to identify and contact you, and ATS checks flag missing contact details.",
                where="Resume header.",
                improve="Replace the placeholder with your real, current details.",
                correction="Bracketed placeholders are ignored by scoring and must be replaced before exporting.",
                placeholders=[placeholder.strip("[]")], risk_level="medium",
            )

    # ---- 7. ATS date consistency for education (missing dates) ----------
    if education_section and education_section.get("entries"):
        for entry in education_section["entries"][:2]:
            if not (entry.get("dates") or "").strip():
                add(
                    {"kind": "entry_field", "section_id": education_section["id"], "entry_id": entry["id"], "field": "dates"},
                    proposal_type="add_missing", title="Add dates to this education entry",
                    original="", proposed="[Start year] - [End year]",
                    what="Add graduation or study dates to the education entry.",
                    why="Education entries without dates are harder for recruiters to verify and can trip ATS date-consistency checks.",
                    where=f"{_section_label(education_section)} — entry '{entry.get('heading') or 'education'}'.",
                    improve="Add the start and end year (or expected graduation year).",
                    correction="Replace placeholders with your real dates; placeholders are ignored by scoring.",
                    section=education_section, entry=entry,
                    placeholders=["Start year", "End year"], risk_level="medium",
                )

    return drafts


# ---------------------------------------------------------------------------
# Proposal persistence
# ---------------------------------------------------------------------------
def _existing_signatures(session: ResumeOptimizationSession) -> set:
    signatures = set()
    for row in ResumeOptimizationProposal.query.filter_by(session_id=session.id).all():
        target_key = json.dumps(row.get_target(), sort_keys=True, ensure_ascii=False)
        signatures.add((target_key, (row.proposed_text or "").strip()))
    return signatures


def _create_proposal_row(session: ResumeOptimizationSession, draft: dict) -> ResumeOptimizationProposal:
    row = ResumeOptimizationProposal(
        session_id=session.id,
        user_id=session.user_id,
        section_id=draft.get("section_id"),
        section_title=draft.get("section_title"),
        entry_id=draft.get("entry_id"),
        target_path_json=json.dumps(draft.get("target") or {}, ensure_ascii=False),
        proposal_type=draft.get("proposal_type") or "improve",
        title=(draft.get("title") or "Suggestion")[:255],
        what=draft.get("what") or "",
        why=draft.get("why") or "",
        where=draft.get("where") or "",
        improve=draft.get("improve") or "",
        correction=draft.get("correction") or "",
        original_text=draft.get("original_text") or "",
        proposed_text=draft.get("proposed_text") or "",
        placeholders_json=json.dumps(draft.get("placeholders") or [], ensure_ascii=False),
        keywords_json=json.dumps(draft.get("keywords") or [], ensure_ascii=False),
        status="PROPOSED",
        risk_level=draft.get("risk_level") or "low",
        source=draft.get("source") or "DETERMINISTIC",
        stale=False,
        applied_patch_json="{}",
    )
    db.session.add(row)
    return row


def _resolve_ai_target(content: dict, suggested_section_id: Optional[str], suggestion: dict) -> Tuple[Optional[dict], Optional[dict], Optional[dict]]:
    """Match an AI suggestion's original_text to an exact existing target."""
    section = None
    if suggested_section_id:
        section = _find_section(content, suggested_section_id)[1]
    candidate_sections = [section] if section else (content.get("sections") or [])
    original = (suggestion.get("original_text") or "").strip()
    if not original:
        return None, None, None
    for sec in candidate_sections:
        if sec is None:
            continue
        for entry in sec.get("entries") or []:
            for bullet in entry.get("bullets") or []:
                if (bullet.get("text") or "").strip() == original:
                    return sec, entry, {"kind": "bullet", "section_id": sec["id"], "entry_id": entry["id"], "bullet_id": bullet["id"]}
            if (entry.get("text") or "").strip() == original:
                return sec, entry, {"kind": "entry_text", "section_id": sec["id"], "entry_id": entry["id"]}
    return None, None, None


def _section_for_ai(section_type: str) -> Optional[dict]:
    return None


def generate_proposals(
    session: ResumeOptimizationSession,
    *,
    sections: Optional[Sequence[str]] = None,
    use_ai: bool = True,
) -> dict:
    content = session.get_working_content()
    report = json.loads(session.after_report_json or "{}")
    if not report:
        report = _recalculate(session)
    snapshot = session.job_snapshot
    metadata = {
        "title": (snapshot.title if snapshot else "") or (report.get("job_requirements") or {}).get("title") or "",
        "company": (snapshot.company if snapshot else "") or "",
        "location": (snapshot.location if snapshot else "") or "",
    }
    selected = {str(item).strip().lower() for item in (sections or []) if str(item).strip()}
    signatures = _existing_signatures(session)

    drafts = _build_deterministic_proposals(content, report, metadata)
    created = 0
    for draft in drafts:
        if selected:
            target_meta = draft.get("target") or {}
            haystack = (
                f"{draft.get('section_id') or ''} {draft.get('section_title') or ''} "
                f"{target_meta.get('section_type') or ''} {target_meta.get('kind') or ''} "
                f"{target_meta.get('field') or ''} {draft.get('proposal_type') or ''} "
                f"{draft.get('title') or ''}"
            ).lower()
            if not any(token in haystack for token in selected):
                continue
        signature = (
            json.dumps(draft.get("target") or {}, sort_keys=True, ensure_ascii=False),
            (draft.get("proposed_text") or "").strip(),
        )
        if signature in signatures:
            continue
        _create_proposal_row(session, draft)
        signatures.add(signature)
        created += 1
    db.session.flush()

    ai_info: Dict[str, Any] = {
        "configured": ai_module.is_configured(),
        "used": False,
        "suggestions": 0,
        "reason": None,
        "quota_exhausted": False,
    }
    ai_allowed = True
    if not use_ai:
        ai_info["reason"] = "AI enrichment was not requested."
        ai_allowed = False
    elif not ai_info["configured"]:
        ai_info["reason"] = "AI provider is not configured; deterministic suggestions are available."
        ai_allowed = False
    else:
        try:
            # Enforce entitlement before spending provider calls. When the free
            # AI quota is exhausted we still serve deterministic suggestions
            # (and keep all manual/deterministic actions available) rather than
            # failing the optimization request.
            ResumeUsageService.check(session.user_id, "optimization_ai", consume=False)
        except ResumeEntitlementError as exc:
            ai_allowed = False
            ai_info["quota_exhausted"] = True
            ai_info["reason"] = (
                "Free monthly AI optimization limit reached; deterministic suggestions are available "
                "and unlimited with a paid plan."
            )
            _ = exc
    if ai_allowed:
        target_types = ["summary", "experience"]
        if selected:
            target_types = [t for t in target_types if any(token in t for token in selected)] or target_types
        matched_flat = report.get("keywords", {}).get("matched", [])
        missing_flat = [i for i in report.get("keywords", {}).get("missing", []) if i.get("category") in ("hard_skills", "soft_skills")]
        verified_skills = [str(item.get("keyword")) for item in matched_flat if item.get("keyword")][:40]
        matched_keywords = [str(item.get("keyword")) for item in matched_flat if item.get("keyword")][:30]
        missing_keywords = [str(item.get("keyword")) for item in missing_flat if item.get("keyword")][:20]
        working_plain = session.working_plain_text or plain_text_for("RESUME", content)
        ai_added = 0
        reasons: List[str] = []
        for sec_type in target_types:
            section = next(iter(_sections_of_type(content, (sec_type,))), None)
            if not section or not section.get("entries"):
                continue
            compact_entries = []
            for entry in section.get("entries")[:4]:
                compact_entries.append({
                    "entry_id": entry.get("id"),
                    "heading": entry.get("heading", ""),
                    "subheading": entry.get("subheading", ""),
                    "dates": entry.get("dates", ""),
                    "text": entry.get("text", ""),
                    "bullets": [{"bullet_id": b.get("id"), "text": b.get("text", "")} for b in (entry.get("bullets") or [])][:8],
                })
            outcome = ai_module.enrich_optimization(
                user_id=session.user_id,
                section_label=sec_type,
                job_title=metadata["title"],
                company=metadata["company"],
                matched_keywords=matched_keywords,
                missing_keywords=missing_keywords,
                verified_skills=verified_skills,
                current_entries=compact_entries,
                allowed_sources=[working_plain],
                cache_material=f"{session.id}:{session.working_revision}:{sec_type}:{session.job_snapshot_id}",
            )
            if not outcome.used_ai or not outcome.data:
                if outcome.fallback_reason:
                    reasons.append(outcome.fallback_reason)
                continue
            for suggestion in outcome.data.get("suggestions", []):
                if suggestion.get("section_id") in (None, ""):
                    suggestion["section_id"] = section["id"]
                sec, entry, target = _resolve_ai_target(content, suggestion.get("section_id"), suggestion)
                if not target or not sec or not entry:
                    continue
                original_text = (suggestion.get("original_text") or "").strip()
                proposed_text = (suggestion.get("proposed_text") or "").strip()
                if not proposed_text or proposed_text == original_text:
                    continue
                signature = (json.dumps(target, sort_keys=True, ensure_ascii=False), proposed_text)
                if signature in signatures:
                    continue
                draft = {
                    "section_id": sec.get("id"),
                    "section_title": _section_label(sec),
                    "entry_id": entry.get("id"),
                    "target": target,
                    "proposal_type": "rewrite",
                    "title": suggestion.get("title") or "AI-suggested rewrite",
                    "original_text": original_text,
                    "proposed_text": proposed_text,
                    "what": suggestion.get("what") or "Rewrite the selected text to better show relevant evidence.",
                    "why": suggestion.get("why") or "The rewrite highlights evidence relevant to this job while keeping your facts.",
                    "where": suggestion.get("where") or f"{_section_label(sec)} section.",
                    "improve": suggestion.get("improve") or "Add a truthful metric or scope if you have one.",
                    "correction": suggestion.get("correction") or "Verify every claim and placeholder before accepting.",
                    "keywords": suggestion.get("keywords") or [],
                    "placeholders": suggestion.get("placeholders") or [],
                    "risk_level": suggestion.get("risk_level") or "medium",
                    "source": "AI",
                }
                _create_proposal_row(session, draft)
                signatures.add(signature)
                ai_added += 1
        if ai_added:
            ResumeUsageService.check(session.user_id, "optimization_ai", consume=True)
            ai_info["used"] = True
            ai_info["suggestions"] = ai_added
        elif reasons:
            ai_info["reason"] = "; ".join(dict.fromkeys(reasons))[:400]

    session.updated_at = datetime.utcnow()
    db.session.commit()
    proposals = (
        ResumeOptimizationProposal.query.filter_by(session_id=session.id)
        .order_by(ResumeOptimizationProposal.id.asc())
        .all()
    )
    return {
        "created": created + ai_info["suggestions"],
        "proposals": [row.to_dict() for row in proposals],
        "ai": ai_info,
        "session": session.to_summary(),
    }


# ---------------------------------------------------------------------------
# Decisions + manual edit + recalculate
# ---------------------------------------------------------------------------
def _sync_working_content(session: ResumeOptimizationSession, content: dict) -> None:
    session.working_content_json = json.dumps(normalize_resume_content(content), ensure_ascii=False)
    session.updated_at = datetime.utcnow()


def accept_proposal(session: ResumeOptimizationSession, proposal: ResumeOptimizationProposal) -> dict:
    if proposal.status == "ACCEPTED":
        return {"proposal": proposal.to_dict(), "session": session.to_summary()}
    if proposal.stale:
        raise OptimizationError(
            "This suggestion is out of date because the document changed. Restore or regenerate suggestions.",
            code="PROPOSAL_STALE", status=409,
        )
    content = session.get_working_content()
    try:
        patch = apply_patch_to_content(content, proposal.get_target(), proposal.proposed_text)
    except OptimizationError as exc:
        if exc.code == "PROPOSAL_TARGET_MISSING":
            proposal.stale = True
            db.session.commit()
        raise
    proposal.applied_patch_json = json.dumps(patch, ensure_ascii=False)
    proposal.status = "ACCEPTED"
    proposal.decided_at = datetime.utcnow()
    _sync_working_content(session, content)
    session.working_revision = int(session.working_revision or 0) + 1
    report = _recalculate(session)
    db.session.commit()
    return {
        "proposal": proposal.to_dict(),
        "session": session.to_summary(),
        "report": report,
    }


def reject_proposal(session: ResumeOptimizationSession, proposal: ResumeOptimizationProposal) -> dict:
    if proposal.status == "REJECTED":
        return {"proposal": proposal.to_dict(), "session": session.to_summary()}
    content = session.get_working_content()
    changed = False
    if proposal.status == "ACCEPTED":
        patch = json.loads(proposal.applied_patch_json or "{}")
        try:
            revert_patch_from_content(content, patch)
        except OptimizationError as exc:
            raise OptimizationError(
                "This change cannot be undone automatically because the text was edited manually. Edit it manually or restore a version.",
                code="REVERT_FAILED", status=409,
            ) from exc
        proposal.applied_patch_json = "{}"
        _sync_working_content(session, content)
        changed = True
    proposal.status = "REJECTED"
    proposal.decided_at = datetime.utcnow()
    report = None
    if changed:
        session.working_revision = int(session.working_revision or 0) + 1
        report = _recalculate(session)
    db.session.commit()
    result = {"proposal": proposal.to_dict(), "session": session.to_summary()}
    if report is not None:
        result["report"] = report
    return result


def restore_proposal(session: ResumeOptimizationSession, proposal: ResumeOptimizationProposal) -> dict:
    if proposal.status == "PROPOSED":
        return {"proposal": proposal.to_dict(), "session": session.to_summary()}
    content = session.get_working_content()
    if proposal.status == "ACCEPTED":
        patch = json.loads(proposal.applied_patch_json or "{}")
        try:
            revert_patch_from_content(content, patch)
        except OptimizationError as exc:
            raise OptimizationError(
                "This change cannot be undone automatically because the text was edited manually. Edit it manually or restore a version.",
                code="REVERT_FAILED", status=409,
            ) from exc
        proposal.applied_patch_json = "{}"
        _sync_working_content(session, content)
        session.working_revision = int(session.working_revision or 0) + 1
    proposal.status = "PROPOSED"
    proposal.decided_at = None
    proposal.stale = False
    report = _recalculate(session)
    db.session.commit()
    return {"proposal": proposal.to_dict(), "session": session.to_summary(), "report": report}


def manual_edit(
    session: ResumeOptimizationSession,
    *,
    content: Optional[Any] = None,
    edit: Optional[dict] = None,
) -> dict:
    current = session.get_working_content()
    edited_target_key = None
    if content is not None:
        new_content = normalize_resume_content(content)
        # Full-document replacement: any pending suggestion may now be stale.
        ResumeOptimizationProposal.query.filter_by(session_id=session.id, status="PROPOSED").update(
            {ResumeOptimizationProposal.stale: True}, synchronize_session=False
        )
    elif isinstance(edit, dict):
        target = edit.get("target")
        text = edit.get("text", "")
        if not isinstance(target, dict):
            raise OptimizationError("Manual edits need a target or full content.", code="INVALID_EDIT", status=422)
        apply_patch_to_content(current, target, str(text if text is not None else ""))
        new_content = current
        edited_target_key = json.dumps(target, sort_keys=True, ensure_ascii=False)
        for row in ResumeOptimizationProposal.query.filter_by(session_id=session.id, status="PROPOSED").all():
            if json.dumps(row.get_target(), sort_keys=True, ensure_ascii=False) == edited_target_key:
                row.stale = True
    else:
        raise OptimizationError("Provide content or an edit target.", code="INVALID_EDIT", status=422)

    _sync_working_content(session, new_content)
    session.manual_edit_count = int(session.manual_edit_count or 0) + 1
    session.working_revision = int(session.working_revision or 0) + 1
    report = _recalculate(session)
    db.session.commit()
    return {
        "session": session.to_summary(),
        "report": report,
        "working_content": session.get_working_content(),
        "working_plain_text": session.working_plain_text,
    }


def recalculate_session(
    session: ResumeOptimizationSession,
    *,
    weights: Optional[dict] = None,
    exclude_keywords: Optional[Iterable[str]] = None,
) -> dict:
    """Deterministic live recalculation. Never calls AI and never uses quota."""
    if weights is not None:
        try:
            validate_weights(weights)
        except ScoringConfigError as exc:
            raise OptimizationError(str(exc), code="INVALID_SCORING_CONFIG", status=422) from exc
    content = session.get_working_content()
    plain, report = _analyze_content(
        session, content, weights=weights, exclude_keywords=exclude_keywords,
    )
    if weights is not None:
        session.weights_json = json.dumps(report.get("weights") or {}, ensure_ascii=False)
    if exclude_keywords is not None:
        session.exclude_keywords_json = json.dumps(sorted(normalize_exclusions(exclude_keywords)), ensure_ascii=False)
    session.working_plain_text = plain
    session.after_score = float(report["score"]["overall"])
    session.after_report_json = json.dumps(report, ensure_ascii=False, default=str)
    session.updated_at = datetime.utcnow()
    db.session.commit()
    return {
        "session": session.to_summary(),
        "report": report,
    }


# ---------------------------------------------------------------------------
# Commit
# ---------------------------------------------------------------------------
def commit_session(
    session: ResumeOptimizationSession,
    *,
    title: Optional[str] = None,
    target: str = "new_document",
    note: Optional[str] = None,
) -> dict:
    """Persist the working copy as a separate document/version.

    The original document is never modified. ``target="version"`` updates the
    previously committed document with a new immutable version when one
    exists; otherwise both modes create a new document.
    """
    content = session.get_working_content()
    if not content.get("sections") and not (content.get("header") or {}).get("name"):
        raise OptimizationError("The optimized document is empty.", code="EMPTY_DOCUMENT", status=422)
    if not session.after_score or not session.after_report_json:
        _recalculate(session)
    accepted = (
        ResumeOptimizationProposal.query.filter_by(session_id=session.id, status="ACCEPTED")
        .order_by(ResumeOptimizationProposal.id.asc())
        .all()
    )
    accepted_ids = [row.id for row in accepted]
    accepted_titles = [row.title for row in accepted]
    target = str(target or "new_document").strip().lower()
    snapshot = session.job_snapshot
    base_title = session.document.title if session.document else "Resume"
    resolved_title = clean_inline(title, max_length=255) or f"{base_title} — Optimized"
    commit_metadata = {
        "optimization_session_id": session.id,
        "source_document_id": session.document_id,
        "source_document_version": int(session.document.current_version_number or 0) if session.document else None,
        "before_score": round(float(session.before_score or 0.0), 1),
        "after_score": round(float(session.after_score or 0.0), 1),
        "accepted_proposal_ids": accepted_ids,
        "accepted_recommendations": accepted_titles,
        "original_preserved": True,
    }
    existing = session.committed_document
    if target == "version" and existing is not None and existing.deleted_at is None:
        updated = update_document_content(
            existing,
            content,
            user_id=session.user_id,
            change_source="OPTIMIZATION",
            change_note=note or f"Optimization session #{session.id}: score {session.before_score} → {session.after_score}",
            save_version_now=True,
            metadata_updates=commit_metadata,
        )
        session.committed_document_id = updated.id
        session.status = "COMMITTED"
        session.updated_at = datetime.utcnow()
        db.session.commit()
        return {
            "document": updated.to_dict(include_content=True),
            "version": updated.current_version_number,
            "session": session.to_summary(),
            "mode": "new_version",
        }

    document = create_document(
        session.user_id,
        document_type="RESUME",
        title=resolved_title,
        content=content,
        source_type="OPTIMIZED",
        template_key=(session.document.template_key if session.document else None) or "modern_professional",
        accent_color=(session.document.accent_color if session.document else None),
        job_snapshot=snapshot.id if snapshot else session.job_snapshot_id,
        opportunity_kind=(snapshot.opportunity_kind if snapshot else None),
        opportunity_ref_id=(snapshot.opportunity_ref_id if snapshot else None),
        opportunity_title=(snapshot.title if snapshot else None) or (session.document.opportunity_title if session.document else None),
        metadata=commit_metadata,
        parent_document_id=session.document_id,
        change_note=note or f"Committed optimized resume from session #{session.id}",
    )
    session.committed_document_id = document.id
    session.status = "COMMITTED"
    session.updated_at = datetime.utcnow()
    db.session.commit()
    return {
        "document": document.to_dict(include_content=True),
        "version": document.current_version_number,
        "session": session.to_summary(),
        "mode": "new_document",
    }


def serialize_optimization_action(action: str) -> str:
    cleaned = str(action or "").strip().lower()
    if cleaned not in RI_OPTIMIZATION_ACTIONS:
        raise OptimizationError(
            "Unknown optimization action. Allowed: " + ", ".join(RI_OPTIMIZATION_ACTIONS) + ".",
            code="INVALID_ACTION", status=422,
        )
    return cleaned
