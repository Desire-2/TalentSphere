"""Candidate Evidence Profile Builder

Constructs a structured, classified evidence profile from all available candidate data.
Every piece of information is tagged with its verification status so downstream
generation can make intelligent decisions about what to include, emphasize, or question.
"""

from __future__ import annotations

import json

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Set
from enum import Enum

from src.models.user import User, JobSeekerProfile
from src.models.profile_extensions import WorkExperience, Education, Certification, Project
from src.services.career_agent.document_extraction import PrivateCareerFileStore


def _iso_date(value: Any) -> Optional[str]:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass
    return str(value)


def _as_list(value: Any) -> List[str]:
    """Normalize JSON arrays, comma-separated strings, or lists into strings."""
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
        if parsed is None:
            return [part.strip() for part in text.split(",") if part.strip()]
    return []



class EvidenceStatus(str, Enum):
    """Verification status of a claim."""
    VERIFIED = "verified"          # Explicitly provided/confirmed by candidate
    INFERRED = "inferred"          # Reasonable interpretation of evidence
    MISSING = "missing"            # Would improve CV but not provided
    UNVERIFIED = "unverified"      # Claim requiring confirmation


class EvidenceCategory(str, Enum):
    """High-level category of evidence."""
    IDENTITY = "identity"
    EMPLOYMENT = "employment"
    EDUCATION = "education"
    CERTIFICATION = "certification"
    SKILL = "skill"
    PROJECT = "project"
    PUBLICATION = "publication"
    AWARD = "award"
    LANGUAGE = "language"
    VOLUNTEER = "volunteer"
    MEMBERSHIP = "membership"
    REFERENCE = "reference"


@dataclass
class EvidenceItem:
    """A single piece of evidence with metadata."""
    evidence_id: str
    category: EvidenceCategory
    status: EvidenceStatus
    source: str                    # e.g., "talent_passport", "cv_upload", "manual_entry", "linkedin"
    payload: Dict[str, Any]        # The actual data
    confidence: float = 1.0        # 0.0 - 1.0
    collected_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    verified_by_user: bool = False
    tags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "category": self.category.value,
            "status": self.status.value,
            "source": self.source,
            "payload": self.payload,
            "confidence": self.confidence,
            "collected_at": self.collected_at,
            "verified_by_user": self.verified_by_user,
            "tags": self.tags,
        }


@dataclass
class MissingInformation:
    """Information that would strengthen the CV but hasn't been provided."""
    field: str                     # e.g., "quantified_achievements", "technical_skills_detail"
    category: EvidenceCategory
    reason: str                    # Why it matters
    impact: str                    # "high" | "medium" | "low"
    suggested_questions: List[str] = field(default_factory=list)
    related_evidence_ids: List[str] = field(default_factory=list)


@dataclass
class CandidateEvidenceProfile:
    """Complete classified evidence profile for a candidate."""
    user_id: int
    identity: Dict[str, Any] = field(default_factory=dict)
    professional_identity: Dict[str, Any] = field(default_factory=dict)
    evidence_sources: List[EvidenceItem] = field(default_factory=list)
    missing_information: List[MissingInformation] = field(default_factory=list)
    career_preferences: Dict[str, Any] = field(default_factory=dict)
    writing_preferences: Dict[str, Any] = field(default_factory=dict)
    generated_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def get_verified_evidence(self, category: Optional[EvidenceCategory] = None) -> List[EvidenceItem]:
        """Get all verified evidence, optionally filtered by category."""
        result = [e for e in self.evidence_sources if e.status == EvidenceStatus.VERIFIED]
        if category:
            result = [e for e in result if e.category == category]
        return result

    def get_inferred_evidence(self, category: Optional[EvidenceCategory] = None) -> List[EvidenceItem]:
        """Get all inferred evidence."""
        result = [e for e in self.evidence_sources if e.status == EvidenceStatus.INFERRED]
        if category:
            result = [e for e in result if e.category == category]
        return result

    def get_evidence_by_id(self, evidence_id: str) -> Optional[EvidenceItem]:
        for e in self.evidence_sources:
            if e.evidence_id == evidence_id:
                return e
        return None

    def get_high_impact_missing(self) -> List[MissingInformation]:
        return [m for m in self.missing_information if m.impact == "high"]

    def compact(self, max_evidence: int = 100) -> Dict[str, Any]:
        """Return a compact representation for prompt inclusion."""
        return {
            "identity": self.identity,
            "professional_identity": self.professional_identity,
            "evidence": [
                {
                    "evidence_id": e.evidence_id,
                    "category": e.category.value,
                    "source": e.source,
                    "payload": e.payload,
                }
                for e in self.evidence_sources[:max_evidence]
            ],
            "missing_information": [
                {
                    "field": m.field,
                    "category": m.category.value,
                    "reason": m.reason,
                    "impact": m.impact,
                    "suggested_questions": m.suggested_questions,
                }
                for m in self.missing_information
            ],
            "career_preferences": self.career_preferences,
            "writing_preferences": self.writing_preferences,
        }


class CandidateEvidenceProfileBuilder:
    """Builds a CandidateEvidenceProfile from all available data sources."""

    def __init__(self, user_id: int):
        self.user_id = user_id
        self.profile = CandidateEvidenceProfile(user_id=user_id)
        self._evidence_counter = 0

    def _next_evidence_id(self, prefix: str = "ev") -> str:
        self._evidence_counter += 1
        return f"{prefix}_{self._evidence_counter}"

    def build_from_talent_passport(self, user: User, profile: JobSeekerProfile) -> "CandidateEvidenceProfileBuilder":
        """Extract evidence from Talent Passport (core profile)."""
        def _get(obj, *names, default=None):
            for name in names:
                value = getattr(obj, name, None)
                if value not in (None, ""):
                    return value
            return default

        # Identity
        full_name = f"{user.first_name or ''} {user.last_name or ''}".strip()
        self.profile.identity = {
            "name": full_name,
            "email": getattr(user, 'email', None),
            "phone": getattr(user, 'phone', None),
            "location": _get(profile, "location", "preferred_location"),
            "linkedin_url": _get(profile, "linkedin_url"),
            "github_url": _get(profile, "github_url"),
            "portfolio_url": _get(profile, "portfolio_url"),
            "website_url": _get(profile, "website_url"),
        }

        # Professional identity
        technical_skills = _as_list(_get(profile, "technical_skills"))
        soft_skills = _as_list(_get(profile, "soft_skills"))
        self.profile.professional_identity = {
            "professional_title": _get(profile, "professional_title"),
            "desired_position": _get(profile, "desired_position"),
            "years_of_experience": _get(profile, "years_of_experience", default=0),
            "career_level": _get(profile, "career_level"),
            "professional_summary": _get(profile, "professional_summary"),
            "preferred_industries": _get(profile, "preferred_industries"),
            "soft_skills": soft_skills,
            "technical_skills": technical_skills,
        }

        # Core skills as verified evidence
        for skill in technical_skills:
            self.profile.evidence_sources.append(EvidenceItem(
                evidence_id=self._next_evidence_id("skill"),
                category=EvidenceCategory.SKILL,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"skill": skill, "type": "technical"},
                confidence=0.9,
                verified_by_user=True,
                tags=["technical", "self_reported"],
            ))

        for skill in soft_skills:
            self.profile.evidence_sources.append(EvidenceItem(
                evidence_id=self._next_evidence_id("skill"),
                category=EvidenceCategory.SKILL,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload={"skill": skill, "type": "soft"},
                confidence=0.8,
                verified_by_user=True,
                tags=["soft", "self_reported"],
            ))

        return self

    def build_from_work_experiences(self, experiences: List[WorkExperience]) -> "CandidateEvidenceProfileBuilder":
        """Extract evidence from work experiences."""
        for exp in experiences:
            title = getattr(exp, "job_title", None) or getattr(exp, "title", None)
            company = getattr(exp, "company_name", None) or getattr(exp, "company", None)
            location = getattr(exp, "company_location", None) or getattr(exp, "location", None)
            achievements = _as_list(getattr(exp, "achievements", None))
            technologies = _as_list(
                getattr(exp, "technologies_used", None) or getattr(exp, "technologies", None)
            )
            evidence_id = self._next_evidence_id("exp")
            payload = {
                "company": company,
                "title": title,
                "location": location,
                "start_date": _iso_date(getattr(exp, "start_date", None)),
                "end_date": _iso_date(getattr(exp, "end_date", None)),
                "is_current": getattr(exp, "is_current", False),
                "description": getattr(exp, "description", None),
                "achievements": achievements,
                "technologies": technologies,
            }
            self.profile.evidence_sources.append(EvidenceItem(
                evidence_id=evidence_id,
                category=EvidenceCategory.EMPLOYMENT,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload=payload,
                confidence=0.95,
                verified_by_user=True,
                tags=["employment", "verified"],
            ))

            # Extract skills from technologies as inferred evidence
            for tech in technologies:
                self.profile.evidence_sources.append(EvidenceItem(
                    evidence_id=self._next_evidence_id("skill"),
                    category=EvidenceCategory.SKILL,
                    status=EvidenceStatus.INFERRED,
                    source="employment_context",
                    payload={"skill": tech, "type": "technical", "context": title},
                    confidence=0.7,
                    tags=["technical", "inferred_from_experience"],
                    related_evidence_ids=[evidence_id],
                ))

        return self

    def build_from_educations(self, educations: List[Education]) -> "CandidateEvidenceProfileBuilder":
        """Extract evidence from education records."""
        for edu in educations:
            payload = {
                "institution": getattr(edu, "institution_name", None) or getattr(edu, "institution", None),
                "degree": (
                    getattr(edu, "degree_title", None)
                    or getattr(edu, "degree", None)
                    or getattr(edu, "degree_type", None)
                ),
                "field_of_study": getattr(edu, "field_of_study", None),
                "location": getattr(edu, "institution_location", None) or getattr(edu, "location", None),
                "start_date": _iso_date(getattr(edu, "start_date", None)),
                "end_date": _iso_date(getattr(edu, "end_date", None)),
                "gpa": getattr(edu, "gpa", None),
                "honors": getattr(edu, "honors", None),
                "description": getattr(edu, "description", None),
            }
            self.profile.evidence_sources.append(EvidenceItem(
                evidence_id=self._next_evidence_id("edu"),
                category=EvidenceCategory.EDUCATION,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload=payload,
                confidence=0.95,
                verified_by_user=True,
                tags=["education", "verified"],
            ))
        return self

    def build_from_certifications(self, certifications: List[Certification]) -> "CandidateEvidenceProfileBuilder":
        """Extract evidence from certifications."""
        for cert in certifications:
            payload = {
                "name": cert.name,
                "issuer": getattr(cert, "issuing_organization", None) or getattr(cert, "issuer", None),
                "date_obtained": _iso_date(
                    getattr(cert, "issue_date", None) or getattr(cert, "date_obtained", None)
                ),
                "expiry_date": _iso_date(getattr(cert, "expiry_date", None)),
                "credential_id": getattr(cert, "credential_id", None),
                "credential_url": getattr(cert, "credential_url", None),
            }
            self.profile.evidence_sources.append(EvidenceItem(
                evidence_id=self._next_evidence_id("cert"),
                category=EvidenceCategory.CERTIFICATION,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload=payload,
                confidence=0.95,
                verified_by_user=True,
                tags=["certification", "verified"],
            ))
        return self

    def build_from_projects(self, projects: List[Project]) -> "CandidateEvidenceProfileBuilder":
        """Extract evidence from projects."""
        for proj in projects:
            payload = {
                "name": proj.name,
                "description": proj.description,
                "technologies": _as_list(
                    getattr(proj, "technologies_used", None) or getattr(proj, "technologies", None)
                ),
                "url": (
                    getattr(proj, "project_url", None)
                    or getattr(proj, "url", None)
                    or getattr(proj, "github_url", None)
                ),
                "start_date": _iso_date(getattr(proj, "start_date", None)),
                "end_date": _iso_date(getattr(proj, "end_date", None)),
                "role": getattr(proj, "role", None),
                "outcomes": getattr(proj, "outcomes", None),
            }
            self.profile.evidence_sources.append(EvidenceItem(
                evidence_id=self._next_evidence_id("proj"),
                category=EvidenceCategory.PROJECT,
                status=EvidenceStatus.VERIFIED,
                source="talent_passport",
                payload=payload,
                confidence=0.9,
                verified_by_user=True,
                tags=["project", "verified"],
            ))
        return self

    def build_from_cv_upload(self, parsed_content: Dict[str, Any], filename: str) -> "CandidateEvidenceProfileBuilder":
        """Extract evidence from uploaded CV (parsed by ResumeIntelligenceParser)."""
        # Header info
        header = parsed_content.get("header", {})
        if header.get("name"):
            self.profile.identity["name"] = header["name"]
        if header.get("email"):
            self.profile.identity["email"] = header["email"]
        if header.get("phone"):
            self.profile.identity["phone"] = header["phone"]
        if header.get("location"):
            self.profile.identity["location"] = header["location"]
        for link in header.get("links", []):
            if "linkedin" in link.lower():
                self.profile.identity["linkedin_url"] = link
            elif "github" in link.lower():
                self.profile.identity["github_url"] = link
            else:
                self.profile.identity.setdefault("portfolio_url", link)

        # Sections
        for section in parsed_content.get("sections", []):
            sec_type = section.get("type", "custom")
            for entry in section.get("entries", []):
                evidence_id = self._next_evidence_id("cv")
                payload = {
                    "section_type": sec_type,
                    "heading": entry.get("heading"),
                    "subheading": entry.get("subheading"),
                    "dates": entry.get("dates"),
                    "location": entry.get("location"),
                    "text": entry.get("text"),
                    "bullets": entry.get("bullets", []),
                }
                category = self._map_section_to_category(sec_type)
                self.profile.evidence_sources.append(EvidenceItem(
                    evidence_id=evidence_id,
                    category=category,
                    status=EvidenceStatus.VERIFIED,
                    source=f"cv_upload:{filename}",
                    payload=payload,
                    confidence=0.85,
                    verified_by_user=False,  # User hasn't explicitly verified each parsed item
                    tags=["cv_parsed", sec_type],
                ))
        return self

    def _map_section_to_category(self, section_type: str) -> EvidenceCategory:
        mapping = {
            "experience": EvidenceCategory.EMPLOYMENT,
            "work_experience": EvidenceCategory.EMPLOYMENT,
            "education": EvidenceCategory.EDUCATION,
            "technical_skills": EvidenceCategory.SKILL,
            "skills": EvidenceCategory.SKILL,
            "projects": EvidenceCategory.PROJECT,
            "certifications": EvidenceCategory.CERTIFICATION,
            "languages": EvidenceCategory.LANGUAGE,
            "volunteer": EvidenceCategory.VOLUNTEER,
            "publications": EvidenceCategory.PUBLICATION,
            "awards": EvidenceCategory.AWARD,
            "memberships": EvidenceCategory.MEMBERSHIP,
        }
        return mapping.get(section_type, EvidenceCategory.SKILL)

    def identify_missing_information(self, target_job: Optional[Dict[str, Any]] = None) -> "CandidateEvidenceProfileBuilder":
        """Analyze profile and identify high-impact missing information."""
        missing = []

        # Check for quantified achievements
        exp_evidence = [e for e in self.profile.evidence_sources if e.category == EvidenceCategory.EMPLOYMENT]
        has_quantified = False
        for exp in exp_evidence:
            for bullet in exp.payload.get("achievements", []):
                if any(char.isdigit() for char in bullet):
                    has_quantified = True
                    break
        if exp_evidence and not has_quantified:
            missing.append(MissingInformation(
                field="quantified_achievements",
                category=EvidenceCategory.EMPLOYMENT,
                reason="Quantified achievements dramatically increase credibility and ATS scoring",
                impact="high",
                suggested_questions=[
                    "Can you add specific metrics to your key achievements (%, $, time saved, revenue generated)?",
                    "What was the measurable impact of your most significant project in each role?",
                ],
                related_evidence_ids=[e.evidence_id for e in exp_evidence[:3]],
            ))

        # Check for technical skills detail
        skill_evidence = [e for e in self.profile.evidence_sources if e.category == EvidenceCategory.SKILL]
        technical_skills = [e for e in skill_evidence if e.payload.get("type") == "technical"]
        if len(technical_skills) < 8:
            missing.append(MissingInformation(
                field="technical_skills_detail",
                category=EvidenceCategory.SKILL,
                reason="ATS systems and recruiters look for 12-20 relevant technical skills",
                impact="high",
                suggested_questions=[
                    "What programming languages, frameworks, and tools have you used in each role?",
                    "Are there specific technologies from the job description you have experience with?",
                ],
                related_evidence_ids=[e.evidence_id for e in technical_skills[:10]],
            ))

        # Check for project details
        project_evidence = [e for e in self.profile.evidence_sources if e.category == EvidenceCategory.PROJECT]
        if not project_evidence and exp_evidence:
            missing.append(MissingInformation(
                field="project_details",
                category=EvidenceCategory.PROJECT,
                reason="Projects demonstrate practical application of skills, especially for technical roles",
                impact="medium",
                suggested_questions=[
                    "Have you worked on any significant projects (professional, academic, or personal) worth highlighting?",
                    "What technologies did you use and what was the outcome?",
                ],
            ))

        # Check for recent education/certifications
        edu_evidence = [e for e in self.profile.evidence_sources if e.category == EvidenceCategory.EDUCATION]
        cert_evidence = [e for e in self.profile.evidence_sources if e.category == EvidenceCategory.CERTIFICATION]
        if not edu_evidence and not cert_evidence:
            missing.append(MissingInformation(
                field="education_certifications",
                category=EvidenceCategory.EDUCATION,
                reason="Formal qualifications strengthen credibility, especially for early-career candidates",
                impact="medium",
                suggested_questions=[
                    "Do you have any degrees, diplomas, or certifications not yet listed?",
                    "Are there relevant online courses or bootcamps you've completed?",
                ],
            ))

        # Job-specific gaps
        if target_job:
            required_skills = target_job.get("required_skills", [])
            preferred_skills = target_job.get("preferred_skills", [])
            all_target_skills = set(required_skills + preferred_skills)
            candidate_skills = set()
            for e in skill_evidence:
                skill_name = e.payload.get("skill", "").lower()
                if skill_name:
                    candidate_skills.add(skill_name)

            missing_skills = all_target_skills - candidate_skills
            if missing_skills:
                missing.append(MissingInformation(
                    field="job_skill_gaps",
                    category=EvidenceCategory.SKILL,
                    reason=f"Job requires {len(missing_skills)} skills not in your profile",
                    impact="high",
                    suggested_questions=[
                        f"Do you have experience with any of these required skills: {', '.join(list(missing_skills)[:5])}?",
                        "Can you describe how you've used related technologies?",
                    ],
                ))

        self.profile.missing_information = missing
        return self

    def build(self) -> CandidateEvidenceProfile:
        """Finalize and return the evidence profile."""
        # Deduplicate evidence by payload content
        seen = set()
        unique_evidence = []
        for e in self.profile.evidence_sources:
            key = (e.category.value, str(sorted(e.payload.items())))
            if key not in seen:
                seen.add(key)
                unique_evidence.append(e)
        self.profile.evidence_sources = unique_evidence
        return self.profile


def build_candidate_evidence_profile(
    user_id: int,
    user: User,
    profile: JobSeekerProfile,
    experiences: List[WorkExperience],
    educations: List[Education],
    certifications: List[Certification],
    projects: List[Project],
    cv_upload_data: Optional[Dict[str, Any]] = None,
    target_job: Optional[Dict[str, Any]] = None,
) -> CandidateEvidenceProfile:
    """Convenience function to build a complete evidence profile."""
    builder = CandidateEvidenceProfileBuilder(user_id)
    builder.build_from_talent_passport(user, profile)
    builder.build_from_work_experiences(experiences)
    builder.build_from_educations(educations)
    builder.build_from_certifications(certifications)
    builder.build_from_projects(projects)
    if cv_upload_data:
        builder.build_from_cv_upload(cv_upload_data, cv_upload_data.get("filename", "uploaded_cv"))
    builder.identify_missing_information(target_job)
    return builder.build()