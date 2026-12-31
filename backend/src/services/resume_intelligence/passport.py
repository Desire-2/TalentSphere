"""Talent Passport (Career Profile) adapters for Resume Intelligence.

Reads the candidate's existing TalentSphere profile and verified profile
extension records. Nothing here writes to profile tables.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .parser import new_id


def _as_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if not value:
        return []
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            return [part.strip() for part in text.split(",") if part.strip()]
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
        if isinstance(parsed, dict):
            return [str(item).strip() for item in parsed.values() if str(item).strip()]
        return [str(parsed).strip()]
    return []


def _fmt_date(value: Any) -> str:
    if not value:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%b %Y")
    return str(value)[:7]


def _date_range(start: Any, end: Any, current: bool = False) -> str:
    start_text = _fmt_date(start)
    if current:
        end_text = "Present"
    else:
        end_text = _fmt_date(end)
    if start_text and end_text:
        return f"{start_text} - {end_text}"
    return start_text or end_text


def collect_passport_facts(user) -> Dict[str, Any]:
    """Collect verified user-provided profile facts as structured JSON."""
    from src.models.user import JobSeekerProfile

    profile = JobSeekerProfile.query.filter_by(user_id=user.id).first()
    name = " ".join(part for part in (user.first_name, user.last_name) if part).strip()
    links: List[str] = []
    if profile:
        for key in ("linkedin_url", "github_url", "portfolio_url", "website_url"):
            value = getattr(profile, key, None)
            if value:
                links.append(str(value).strip())

    facts: Dict[str, Any] = {
        "name": name,
        "email": (user.email or "").strip(),
        "phone": (getattr(user, "phone", None) or "").strip(),
        "location": ((getattr(profile, "preferred_location", None) if profile else None) or getattr(user, "location", None) or "").strip(),
        "professional_title": ((profile.professional_title or profile.desired_position) if profile else "") or "",
        "summary": (profile.professional_summary if profile else "") or (getattr(user, "bio", None) or ""),
        "years_of_experience": int(profile.years_of_experience or 0) if profile else 0,
        "education_level": (profile.education_level if profile else "") or "",
        "links": links,
        "technical_skills": _as_list(profile.technical_skills if profile else None),
        "soft_skills": _as_list(profile.soft_skills if profile else None),
        "skills": _as_list(profile.skills if profile else None),
        "certifications": _as_list(profile.certifications if profile else None),
        "experience": [],
        "education": [],
        "projects": [],
        "certifications_detail": [],
        "languages": [],
        "volunteer": [],
        "memberships": [],
    }
    if profile and facts["skills"]:
        merged = list(dict.fromkeys(facts["skills"] + facts["technical_skills"]))
        facts["technical_skills"] = merged

    try:
        from src.models.profile_extensions import (
            Certification,
            Education,
            Language,
            ProfessionalMembership,
            Project,
            VolunteerExperience,
            WorkExperience,
        )
    except Exception:  # pragma: no cover - models always exist in the app
        return facts

    for row in WorkExperience.query.filter_by(user_id=user.id).order_by(WorkExperience.display_order.asc(), WorkExperience.id.asc()).all():
        bullets: List[str] = []
        if row.description:
            bullets.append(str(row.description).strip())
        for value in _as_list(row.achievements) + _as_list(row.key_responsibilities):
            if value and value not in bullets:
                bullets.append(value)
        technologies = _as_list(row.technologies_used)
        if technologies:
            bullets.append("Technologies: " + ", ".join(technologies))
        facts["experience"].append({
            "job_title": row.job_title or "",
            "company": row.company_name or "",
            "location": row.company_location or "",
            "dates": _date_range(row.start_date, row.end_date, bool(row.is_current)),
            "bullets": bullets,
        })

    for row in Education.query.filter_by(user_id=user.id).order_by(Education.display_order.asc(), Education.id.asc()).all():
        heading = row.degree_title or " ".join(part for part in (row.degree_type, row.field_of_study) if part)
        extras: List[str] = []
        if row.gpa:
            extras.append(f"GPA: {row.gpa}/{row.gpa_scale or 4.0}")
        if row.honors:
            extras.append(str(row.honors))
        facts["education"].append({
            "heading": heading,
            "institution": row.institution_name or "",
            "location": row.institution_location or "",
            "dates": _date_range(row.start_date, row.graduation_date or row.end_date, bool(row.is_current)),
            "text": "; ".join(extras),
        })

    for row in Certification.query.filter_by(user_id=user.id).order_by(Certification.id.asc()).all():
        facts["certifications_detail"].append({
            "name": row.name or "",
            "issuer": row.issuing_organization or "",
            "dates": _fmt_date(row.issue_date),
            "text": str(row.description or "").strip(),
        })

    for row in Project.query.filter_by(user_id=user.id).order_by(Project.display_order.asc(), Project.id.asc()).all():
        bullets: List[str] = []
        if row.description:
            bullets.append(str(row.description).strip())
        technologies = _as_list(row.technologies_used)
        if technologies:
            bullets.append("Technologies: " + ", ".join(technologies))
        for value in _as_list(row.key_features) + _as_list(row.outcomes):
            if value and value not in bullets:
                bullets.append(value)
        facts["projects"].append({
            "heading": row.name or "",
            "subheading": row.role or "",
            "dates": _date_range(row.start_date, row.end_date, bool(row.is_ongoing)),
            "bullets": bullets,
            "url": row.project_url or row.github_url or row.demo_url or "",
        })

    for row in Language.query.filter_by(user_id=user.id).order_by(Language.display_order.asc(), Language.id.asc()).all():
        label = " — ".join(part for part in (row.language, row.proficiency_level) if part)
        if row.certification:
            label += f" ({row.certification}{', ' + str(row.certification_score) if row.certification_score else ''})"
        if label:
            facts["languages"].append(label)

    for row in VolunteerExperience.query.filter_by(user_id=user.id).order_by(VolunteerExperience.id.asc()).all():
        bullets: List[str] = []
        if row.description:
            bullets.append(str(row.description).strip())
        for value in _as_list(row.responsibilities):
            if value not in bullets:
                bullets.append(value)
        if row.impact and str(row.impact).strip() not in bullets:
            bullets.append(str(row.impact).strip())
        facts["volunteer"].append({
            "heading": row.role or "",
            "subheading": row.organization or "",
            "dates": _date_range(row.start_date, row.end_date, bool(row.is_current)),
            "bullets": bullets,
        })

    for row in ProfessionalMembership.query.filter_by(user_id=user.id).order_by(ProfessionalMembership.id.asc()).all():
        facts["memberships"].append({
            "heading": row.organization_name or "",
            "subheading": row.membership_type or "",
            "dates": _date_range(row.start_date, row.end_date, bool(row.is_current)),
            "text": str(row.description or "").strip(),
        })

    return facts


def _bullet_list(values: List[str]) -> List[dict]:
    return [{"id": new_id("b"), "text": text} for text in values if text][:12]


def build_resume_content_from_passport(user) -> tuple:
    """Create builder-ready CV content from the Talent Passport."""
    facts = collect_passport_facts(user)
    content: Dict[str, Any] = {
        "header": {
            "name": facts["name"],
            "professional_title": facts["professional_title"],
            "email": facts["email"],
            "phone": facts["phone"],
            "location": facts["location"],
            "links": facts["links"][:6],
        },
        "sections": [],
    }
    placeholders: List[str] = []

    if facts["summary"]:
        content["sections"].append({
            "id": new_id("s"), "type": "summary", "title": "Professional Summary",
            "entries": [{"id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "", "text": facts["summary"], "bullets": []}],
        })
    if facts["experience"]:
        entries = []
        for item in facts["experience"]:
            entries.append({
                "id": new_id("e"), "heading": item["job_title"], "subheading": item["company"],
                "dates": item["dates"], "location": item["location"], "text": "",
                "bullets": _bullet_list(item["bullets"]),
            })
        content["sections"].append({"id": new_id("s"), "type": "experience", "title": "Work Experience", "entries": entries})
    if facts["education"]:
        entries = []
        for item in facts["education"]:
            entries.append({
                "id": new_id("e"), "heading": item["heading"], "subheading": item["institution"],
                "dates": item["dates"], "location": item["location"], "text": item["text"], "bullets": [],
            })
        content["sections"].append({"id": new_id("s"), "type": "education", "title": "Education", "entries": entries})
    elif facts["education_level"]:
        placeholders.append("education.institution")
        content["sections"].append({
            "id": new_id("s"), "type": "education", "title": "Education",
            "entries": [{
                "id": new_id("e"), "heading": str(facts["education_level"]).title(),
                "subheading": "[Institution name]", "dates": "[Start year] - [End year]", "location": "",
                "text": "Add your institution, field of study and dates.", "bullets": [],
                "placeholders": ["Institution name", "Start year", "End year"],
            }],
        })
    if facts["technical_skills"] or facts["soft_skills"]:
        if facts["technical_skills"]:
            content["sections"].append({
                "id": new_id("s"), "type": "technical_skills", "title": "Technical Skills",
                "entries": [{"id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "", "text": ", ".join(facts["technical_skills"]), "bullets": []}],
            })
        if facts["soft_skills"]:
            content["sections"].append({
                "id": new_id("s"), "type": "soft_skills", "title": "Soft Skills",
                "entries": [{"id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "", "text": ", ".join(facts["soft_skills"]), "bullets": []}],
            })
    if facts["projects"]:
        entries = [{
            "id": new_id("e"), "heading": item["heading"], "subheading": item["subheading"],
            "dates": item["dates"], "location": "", "text": "", "bullets": _bullet_list(item["bullets"]),
        } for item in facts["projects"]]
        content["sections"].append({"id": new_id("s"), "type": "projects", "title": "Projects", "entries": entries})
    cert_names = [item["name"] for item in facts["certifications_detail"] if item["name"]] or facts["certifications"]
    if cert_names:
        entries = []
        details = facts["certifications_detail"] or [{"name": name, "issuer": "", "dates": "", "text": ""} for name in cert_names]
        for item in details:
            entries.append({
                "id": new_id("e"), "heading": item["name"], "subheading": item["issuer"],
                "dates": item["dates"], "location": "", "text": item["text"], "bullets": [],
            })
        content["sections"].append({"id": new_id("s"), "type": "certifications", "title": "Certifications", "entries": entries})
    if facts["languages"]:
        content["sections"].append({
            "id": new_id("s"), "type": "languages", "title": "Languages",
            "entries": [{"id": new_id("e"), "heading": "", "subheading": "", "dates": "", "location": "", "text": ", ".join(facts["languages"]), "bullets": []}],
        })
    if facts["volunteer"]:
        entries = [{
            "id": new_id("e"), "heading": item["heading"], "subheading": item["subheading"],
            "dates": item["dates"], "location": "", "text": "", "bullets": _bullet_list(item["bullets"]),
        } for item in facts["volunteer"]]
        content["sections"].append({"id": new_id("s"), "type": "volunteer", "title": "Volunteer Experience", "entries": entries})
    if facts["memberships"]:
        entries = [{
            "id": new_id("e"), "heading": item["heading"], "subheading": item["subheading"],
            "dates": item["dates"], "location": "", "text": item["text"], "bullets": [],
        } for item in facts["memberships"]]
        content["sections"].append({"id": new_id("s"), "type": "memberships", "title": "Professional Memberships", "entries": entries})

    metadata = {
        "imported_from": "TALENT_PASSPORT",
        "missing_fields": [key for key in ("phone", "location", "professional_title", "summary") if not facts.get(key)],
        "missing_sections": [name for name, present in (
            ("experience", bool(facts["experience"])),
            ("education", bool(facts["education"])),
            ("skills", bool(facts["technical_skills"] or facts["soft_skills"])),
        ) if not present],
        "placeholders": placeholders,
        "verified_facts": facts,
    }
    return content, metadata
