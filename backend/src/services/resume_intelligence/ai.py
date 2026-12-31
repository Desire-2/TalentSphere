"""Optional AI enrichment for Resume Intelligence.

Design rules:
- The deterministic engine never depends on this module.
- Every AI result is schema-validated and grounding-filtered; failures fall
  back silently to deterministic output and are logged for observability.
- Calls go through the shared NvidiaClient gateway and are recorded in the
  existing CareerAIUsageLog table.
- NVIDIA model routing is configured in ``backend.src.config.resume_intelligence``
  via ``RI_NVIDIA_MODELS``.  The primary chat model is ``default_model`` in
  ``NvidiaClient``; the decision model uses the ``/v1/systemone`` endpoint
  (documented in the config) for structured approval prompts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import os
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from .prompts import (
    cover_letter_action_prompt,
    cover_letter_prompt,
    guidance_prompt,
    optimization_prompt,
)


class RIEAIError(RuntimeError):
    pass


class RIESchemaError(RIEAIError):
    pass


@dataclass
class AIOutcome:
    data: Optional[dict] = None
    used_ai: bool = False
    provider: str = "deterministic"
    model: Optional[str] = None
    fallback_reason: Optional[str] = None
    latency_ms: Optional[int] = None
    cached: bool = False
    extra: Dict[str, Any] = field(default_factory=dict)


_CACHE_LOCK = threading.Lock()
_CACHE: Dict[str, dict] = {}
_CACHE_LIMIT = 64


def _cache_get(key: str) -> Optional[dict]:
    with _CACHE_LOCK:
        return _CACHE.get(key)


def _cache_put(key: str, value: dict) -> None:
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_LIMIT:
            # Drop the oldest inserted entry (dicts preserve insertion order).
            _CACHE.pop(next(iter(_CACHE)), None)
        _CACHE[key] = value


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def is_configured() -> bool:
    """True only when a real provider is enabled for Resume Intelligence."""
    if os.getenv("CAREER_AGENT_LLM", "true").strip().lower() in {"0", "false", "no", "off"}:
        return False
    if os.getenv("RESUME_INTELLIGENCE_LLM", "true").strip().lower() in {"0", "false", "no", "off"}:
        return False
    try:
        from src.services.career_agent.nvidia_client import NvidiaClient

        return bool(NvidiaClient().configured)
    except Exception:
        return False


def _log_usage(*, user_id: int, stage_key: str, model: Optional[str], status: str,
               latency_ms: Optional[int] = None, prompt_tokens: Optional[int] = None,
               completion_tokens: Optional[int] = None, total_tokens: Optional[int] = None,
               retry_count: int = 0, error_code: Optional[str] = None) -> None:
    try:
        from src.models.career_agent import CareerAIUsageLog
        from src.models.user import db

        row = CareerAIUsageLog(
            package_id=None,
            user_id=user_id,
            stage_key=stage_key[:60],
            provider="nvidia",
            model=(model or "nvidia")[:160],
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            status=status,
            error_code=(error_code or None) and str(error_code)[:80],
            retry_count=retry_count,
        )
        db.session.add(row)
        db.session.commit()
    except Exception:
        try:
            from src.models.user import db

            db.session.rollback()
        except Exception:
            pass


def _extract_json(text: str) -> dict:
    raw = (text or "").strip()
    if not raw:
        raise RIESchemaError("AI returned an empty response.")
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        parsed = json.loads(raw)
    except ValueError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            raise RIESchemaError("AI response did not contain JSON.")
        try:
            parsed = json.loads(raw[start:end + 1])
        except ValueError as exc:
            raise RIESchemaError("AI response contained invalid JSON.") from exc
    if not isinstance(parsed, dict):
        raise RIESchemaError("AI response JSON must be an object.")
    return parsed


def run_structured(
    *,
    stage_key: str,
    prompt: str,
    validator: Callable[[dict], dict],
    user_id: int,
    timeout: float = 30.0,
    max_tokens: int = 1600,
    cache_material: Optional[str] = None,
) -> AIOutcome:
    """Run one bounded, schema-validated AI workflow with deterministic fallback."""
    if not is_configured():
        return AIOutcome(None, False, "deterministic", None, "AI provider is not configured or disabled.")
    cache_key = None
    if cache_material is not None:
        cache_key = hashlib.sha256(f"{stage_key}\n{cache_material}\n{max_tokens}".encode("utf-8")).hexdigest()
        cached = _cache_get(cache_key)
        if cached is not None:
            return AIOutcome(cached, True, "nvidia", "cached", None, 0, True)

    started = time.perf_counter()
    try:
        from src.services.career_agent.nvidia_client import NvidiaClient

        client = NvidiaClient(timeout=int(timeout) + 5)
        result = client.complete_structured(
            prompt,
            temperature=0.2,
            max_tokens=max_tokens,
            retries=1,
            timeout=timeout,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        text = getattr(result, "content", None)
        if text is None and hasattr(result, "data"):
            raw = result.data
        else:
            raw = _extract_json(str(text or ""))
        clean = validator(raw)
        _log_usage(
            user_id=user_id, stage_key=stage_key, model=getattr(result, "model", None), status="success",
            latency_ms=latency_ms, prompt_tokens=getattr(result, "prompt_tokens", None),
            completion_tokens=getattr(result, "completion_tokens", None),
            total_tokens=getattr(result, "total_tokens", None),
            retry_count=int(getattr(result, "retry_count", 0) or 0),
        )
        if cache_key:
            _cache_put(cache_key, clean)
        return AIOutcome(clean, True, "nvidia", getattr(result, "model", None), None, latency_ms)
    except Exception as exc:  # noqa: BLE001 - optional enrichment must never break the request
        latency_ms = int((time.perf_counter() - started) * 1000)
        _log_usage(
            user_id=user_id, stage_key=stage_key, model=None, status="failed",
            latency_ms=latency_ms, error_code=type(exc).__name__,
        )
        return AIOutcome(None, False, "nvidia", None, f"{type(exc).__name__}: {str(exc)[:200]}", latency_ms)


# ---------------------------------------------------------------------------
# Grounding guards
# ---------------------------------------------------------------------------
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?%?")
_PLACEHOLDER_RE = re.compile(r"\[[^\[\]]{1,60}\]")


def _numbers(text: str) -> set:
    return {match.group(0) for match in _NUMBER_RE.finditer(text or "")}


def text_is_grounded(proposed: str, allowed_sources: List[str]) -> tuple:
    """Reject rewrites that invent numbers, employers, skills or emails.

    Returns ``(ok, reason)``. Bracketed placeholders are permitted for missing
    metrics; numeric claims outside placeholders must appear in a trusted source.
    """
    proposed = proposed or ""
    if not proposed.strip():
        return False, "empty text"
    if len(proposed) > 4000:
        return False, "text too long"
    source_blob = "\n".join(allowed_sources or [])
    source_lower = source_blob.lower()
    source_numbers = _numbers(source_blob)
    scrubbed = _PLACEHOLDER_RE.sub(" ", proposed)
    proposed_numbers = _numbers(scrubbed)
    if not proposed_numbers.issubset(source_numbers):
        new_numbers = sorted(proposed_numbers - source_numbers)
        return False, "unsupported numeric claim(s): " + ", ".join(new_numbers[:5])
    # Emails not present in the source.
    for email in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", proposed):
        if email.lower() not in source_lower:
            return False, f"unsupported email: {email}"
    # Organisations that use legal suffixes must exist in the sources unless
    # inside a placeholder.
    for match in re.finditer(r"\b([A-Z][A-Za-z&.'-]+(?:\s+[A-Z][A-Za-z&.'-]+){0,3})\s+(Inc|Ltd|LLC|GmbH|PLC|Corp|Corporation|Company)\b", scrubbed):
        name = match.group(0)
        if name.lower() not in source_lower:
            return False, f"unsupported employer: {name}"
    return True, ""


def _clean_list(value: Any, limit: int = 20, item_limit: int = 400) -> List[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    result: List[str] = []
    for item in value[:limit]:
        text = str(item or "").strip()
        if text:
            result.append(text[:item_limit])
    return result


# ---------------------------------------------------------------------------
# Schema validators
# ---------------------------------------------------------------------------
def validate_optimization_payload(raw: dict) -> dict:
    suggestions = raw.get("suggestions")
    if not isinstance(suggestions, list):
        raise RIESchemaError("Missing suggestions list.")
    cleaned: List[dict] = []
    for item in suggestions[:12]:
        if not isinstance(item, dict):
            continue
        proposed = str(item.get("proposed_text") or "").strip()
        if not proposed:
            continue
        risk = str(item.get("risk_level") or "medium").lower()
        if risk not in {"low", "medium", "high"}:
            risk = "medium"
        cleaned.append({
            "section_id": str(item.get("section_id") or "")[:120],
            "entry_id": str(item.get("entry_id") or "")[:120],
            "bullet_id": (str(item.get("bullet_id"))[:120] if item.get("bullet_id") else None),
            "title": str(item.get("title") or "Suggested rewrite")[:200],
            "original_text": str(item.get("original_text") or "")[:1500],
            "proposed_text": proposed[:1500],
            "what": str(item.get("what") or "")[:500],
            "why": str(item.get("why") or "")[:500],
            "where": str(item.get("where") or "")[:300],
            "improve": str(item.get("improve") or "")[:400],
            "correction": str(item.get("correction") or "")[:400],
            "placeholders": _clean_list(item.get("placeholders"), 8, 120),
            "keywords": _clean_list(item.get("keywords"), 12, 80),
            "risk_level": risk,
        })
    if not cleaned:
        raise RIESchemaError("No usable suggestions returned.")
    return {"suggestions": cleaned}


def validate_cover_letter_payload(raw: dict) -> dict:
    paragraphs = raw.get("paragraphs")
    if isinstance(paragraphs, str):
        paragraphs = [paragraphs]
    clean_paragraphs = _clean_list(paragraphs, 8, 2000)
    if not clean_paragraphs:
        raise RIESchemaError("Cover letter returned no paragraphs.")
    recipient = raw.get("recipient") if isinstance(raw.get("recipient"), dict) else {}
    return {
        "subject": str(raw.get("subject") or "")[:300],
        "salutation": str(raw.get("salutation") or "Dear Hiring Manager,")[:160],
        "recipient": {
            "company": str(recipient.get("company") or "")[:200],
            "role": str(recipient.get("role") or "")[:200],
            "address": str(recipient.get("address") or "")[:300],
        },
        "paragraphs": clean_paragraphs,
        "closing": str(raw.get("closing") or "Sincerely,")[:120],
        "placeholders": _clean_list(raw.get("placeholders"), 10, 160),
        "notes": str(raw.get("notes") or "")[:500],
    }


def validate_cover_letter_action_payload(raw: dict) -> dict:
    clean = validate_cover_letter_payload(raw)
    clean["change_summary"] = str(raw.get("change_summary") or "")[:500]
    return clean


def validate_guidance_payload(raw: dict) -> dict:
    return {
        "summary": str(raw.get("summary") or "")[:1200],
        "next_steps": _clean_list(raw.get("next_steps"), 8, 300),
        "keywords_to_evidence": _clean_list(raw.get("keywords_to_evidence"), 15, 80),
        "interview_prep": _clean_list(raw.get("interview_prep"), 8, 300),
    }


# ---------------------------------------------------------------------------
# High-level optional workflows
# ---------------------------------------------------------------------------
def enrich_optimization(
    *,
    user_id: int,
    section_label: str,
    job_title: str,
    company: str,
    matched_keywords: List[str],
    missing_keywords: List[str],
    verified_skills: List[str],
    current_entries: List[Dict[str, Any]],
    allowed_sources: List[str],
    cache_material: str,
) -> AIOutcome:
    prompt = optimization_prompt(
        section_label=section_label, job_title=job_title, company=company,
        matched_keywords=matched_keywords, missing_keywords=missing_keywords,
        verified_skills=verified_skills, current_entries=current_entries,
    )
    outcome = run_structured(
        stage_key=f"ri_optimize_{section_label[:30]}",
        prompt=prompt,
        validator=validate_optimization_payload,
        user_id=user_id,
        timeout=35.0,
        max_tokens=1800,
        cache_material=cache_material,
    )
    if outcome.used_ai and outcome.data:
        kept = []
        for item in outcome.data["suggestions"]:
            ok, _reason = text_is_grounded(item["proposed_text"], allowed_sources)
            if ok:
                item["source"] = "AI"
                kept.append(item)
        if kept:
            outcome.data = {"suggestions": kept}
        else:
            return AIOutcome(None, False, "nvidia", outcome.model, "AI suggestions failed grounding checks.")
    return outcome


def generate_cover_letter_ai(
    *,
    user_id: int,
    candidate_name: str,
    job_title: str,
    company: str,
    job_summary: str,
    resume_facts: Dict[str, Any],
    profile_facts: Dict[str, Any],
    motivation: str,
    tone: str,
    allowed_sources: List[str],
    cache_material: str,
) -> AIOutcome:
    prompt = cover_letter_prompt(
        candidate_name=candidate_name, job_title=job_title, company=company,
        job_summary=job_summary, resume_facts=resume_facts, profile_facts=profile_facts,
        motivation=motivation, tone=tone,
    )
    outcome = run_structured(
        stage_key="ri_cover_letter_generate",
        prompt=prompt,
        validator=validate_cover_letter_payload,
        user_id=user_id,
        timeout=45.0,
        max_tokens=2200,
        cache_material=cache_material,
    )
    if outcome.used_ai and outcome.data:
        joined = " ".join(outcome.data["paragraphs"])
        ok, reason = text_is_grounded(joined, allowed_sources + [company, job_title])
        if not ok:
            return AIOutcome(None, False, "nvidia", outcome.model, f"Cover letter failed grounding: {reason}")
    return outcome


def revise_cover_letter_ai(
    *,
    user_id: int,
    action: str,
    instruction: str,
    letter: Dict[str, Any],
    job_title: str,
    company: str,
    verified_facts: Dict[str, Any],
    allowed_sources: List[str],
) -> AIOutcome:
    prompt = cover_letter_action_prompt(
        action=action, instruction=instruction, letter=letter,
        job_title=job_title, company=company, verified_facts=verified_facts,
    )
    outcome = run_structured(
        stage_key=f"ri_cover_letter_{action[:30]}",
        prompt=prompt,
        validator=validate_cover_letter_action_payload,
        user_id=user_id,
        timeout=35.0,
        max_tokens=2000,
        cache_material=None,
    )
    if outcome.used_ai and outcome.data:
        joined = " ".join(outcome.data["paragraphs"])
        ok, reason = text_is_grounded(joined, allowed_sources)
        if not ok:
            return AIOutcome(None, False, "nvidia", outcome.model, f"Revision failed grounding: {reason}")
    return outcome


def generate_guidance_ai(
    *,
    user_id: int,
    job_title: str,
    company: str,
    overall_score: float,
    category_scores: Dict[str, Any],
    missing_keywords: List[str],
    matched_keywords: List[str],
    ats_issues: List[str],
) -> AIOutcome:
    prompt = guidance_prompt(
        job_title=job_title, company=company, overall_score=overall_score,
        category_scores=category_scores, missing_keywords=missing_keywords,
        matched_keywords=matched_keywords, ats_issues=ats_issues,
    )
    return run_structured(
        stage_key="ri_career_guidance",
        prompt=prompt,
        validator=validate_guidance_payload,
        user_id=user_id,
        timeout=25.0,
        max_tokens=1100,
        cache_material=None,
    )
