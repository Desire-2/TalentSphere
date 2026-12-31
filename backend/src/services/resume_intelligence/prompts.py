"""Prompt templates for optional AI enrichment in Resume Intelligence.

Matching, scoring, ATS checks and plain suggestions are deterministic and never
use these prompts. They are only used for optional, schema-validated enrichment
(rewording suggestions, richer cover letters) when an AI provider is configured.
Every prompt carries the same grounding contract: never invent employers,
dates, degrees, certifications, metrics or skills, and use bracketed
placeholders when a detail is missing.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

GROUNDING_RULES = (
    "GROUNDING RULES (mandatory):\n"
    "1. Use ONLY facts present in the provided resume/cover-letter text, verified profile facts and job text.\n"
    "2. Never invent or change employers, job titles, dates, degrees, institutions, certifications, numbers or metrics.\n"
    "3. If a measurable detail is missing, write a clear placeholder such as [X%] or [number of users] instead of inventing one.\n"
    "4. Never add a skill, tool or qualification unless it appears in the verified facts provided.\n"
    "5. Do not copy sentences from the job description; reflect the candidate's real evidence.\n"
    "6. Return valid JSON only, matching the requested schema exactly. No markdown fences."
)


def _compact(value: Any, limit: int = 6000) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str) if not isinstance(value, str) else value
    return text[:limit]


def optimization_prompt(
    *,
    section_label: str,
    job_title: str,
    company: str,
    matched_keywords: List[str],
    missing_keywords: List[str],
    verified_skills: List[str],
    current_entries: List[Dict[str, Any]],
) -> str:
    payload = {
        "section": section_label,
        "job_title": job_title,
        "company": company,
        "matched_keywords": matched_keywords[:30],
        "missing_keywords_from_job": missing_keywords[:20],
        "verified_skills_from_resume": verified_skills[:40],
        "current_entries": current_entries[:12],
    }
    return (
        "You are an ATS-aware resume editor. Suggest concrete rewrites for the section below.\n"
        "Only use skills that are in verified_skills_from_resume. Missing job keywords may be suggested ONLY as a "
        "placeholder with a note if the candidate confirms them; never insert them as if already evidenced.\n"
        f"{GROUNDING_RULES}\n\n"
        "Return JSON with this exact shape:\n"
        '{"suggestions": [{"section_id": "string", "entry_id": "string", "bullet_id": "string or null", '
        '"title": "short label", "original_text": "exact existing text", "proposed_text": "rewritten text", '
        '"what": "what changes", "why": "why it helps for this job", "where": "where in the resume", '
        '"improve": "how to improve further", "correction": "assumption or detail to verify", '
        '"placeholders": ["bracketed placeholders"], "keywords": ["job keywords addressed"], '
        '"risk_level": "low|medium|high"}]}\n\n'
        "Input:\n" + _compact(payload, 9000)
    )


def cover_letter_prompt(
    *,
    candidate_name: str,
    job_title: str,
    company: str,
    job_summary: str,
    resume_facts: Dict[str, Any],
    profile_facts: Dict[str, Any],
    motivation: str,
    tone: str,
) -> str:
    payload = {
        "candidate_name": candidate_name,
        "job_title": job_title,
        "company": company,
        "job_text_excerpt": job_summary[:4500],
        "resume_facts": resume_facts,
        "profile_facts": profile_facts,
        "motivation": motivation[:1200],
        "tone": tone,
    }
    return (
        "You write concise, specific, natural cover letters (3-5 paragraphs, 220-360 words).\n"
        "Open with the role and a truthful hook, connect 2-3 verified achievements to the job's needs, "
        "show motivation for this organisation, and close with a clear call to action.\n"
        f"{GROUNDING_RULES}\n"
        "Use [Company] / [Role] / [specific detail] placeholders when the job or candidate detail is not supplied; "
        "never invent a company name, hiring manager, achievement or metric.\n\n"
        "Return JSON with this exact shape:\n"
        '{"subject": "string", "salutation": "string", "paragraphs": ["string", "..."], '
        '"closing": "string", "placeholders": ["..."], "notes": "short note about assumptions"}\n\n'
        "Input:\n" + _compact(payload, 12000)
    )


def cover_letter_action_prompt(
    *,
    action: str,
    instruction: str,
    letter: Dict[str, Any],
    job_title: str,
    company: str,
    verified_facts: Dict[str, Any],
) -> str:
    payload = {
        "action": action,
        "instruction": instruction,
        "letter": letter,
        "job_title": job_title,
        "company": company,
        "verified_facts": verified_facts,
    }
    return (
        "You revise an existing cover letter. Preserve every factual claim; never add new employers, metrics, "
        f"degrees or skills.\n{GROUNDING_RULES}\n"
        "Return JSON with this exact shape:\n"
        '{"subject": "string", "recipient": {"company": "string", "role": "string", "address": "string", '
        '"salutation": "string"}, "paragraphs": ["string", "..."], "closing": "string", '
        '"placeholders": ["..."], "change_summary": "string"}\n\n'
        "Input:\n" + _compact(payload, 9000)
    )


def guidance_prompt(
    *,
    job_title: str,
    company: str,
    overall_score: float,
    category_scores: Dict[str, Any],
    missing_keywords: List[str],
    matched_keywords: List[str],
    ats_issues: List[str],
) -> str:
    payload = {
        "job_title": job_title,
        "company": company,
        "overall_score": overall_score,
        "category_scores": category_scores,
        "missing_keywords": missing_keywords[:25],
        "matched_keywords": matched_keywords[:25],
        "ats_issues": ats_issues[:15],
    }
    return (
        "You are a practical career coach. Give concise, honest guidance based ONLY on this match analysis. "
        "Never promise interviews or claim this is an employer ATS score.\n"
        f"{GROUNDING_RULES}\n"
        "Return JSON: {\"summary\": \"string\", \"next_steps\": [\"string\"], "
        "\"keywords_to_evidence\": [\"string\"], \"interview_prep\": [\"string\"]}\n\n"
        "Input:\n" + _compact(payload, 5000)
    )
