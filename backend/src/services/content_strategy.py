"""Content Strategy Engine

Determines the professional positioning, narrative angle, section priorities,
and writing strategy before any CV content is generated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Set
from enum import Enum
from collections import Counter

from src.services.candidate_evidence import CandidateEvidenceProfile, EvidenceCategory, EvidenceStatus
from src.services.job_requirements import JobAnalysis, JobRequirement, JobResponsibility, RequirementPriority


class ProfessionFamily(str, Enum):
    """High-level profession families with distinct CV strategies."""
    SOFTWARE_ENGINEERING = "software_engineering"
    DATA_SCIENCE_AI = "data_science_ai"
    DEVOPS_CLOUD = "devops_cloud"
    PRODUCT_MANAGEMENT = "product_management"
    PROJECT_MANAGEMENT = "project_management"
    DESIGN_UX = "design_ux"
    MARKETING_GROWTH = "marketing_growth"
    SALES_BD = "sales_business_development"
    FINANCE_ACCOUNTING = "finance_accounting"
    HR_TALENT = "hr_talent"
    OPERATIONS = "operations"
    EXECUTIVE_LEADERSHIP = "executive_leadership"
    ACADEMIC_RESEARCH = "academic_research"
    HEALTHCARE = "healthcare"
    EDUCATION = "education"
    GENERAL = "general"


class SeniorityTier(str, Enum):
    ENTRY = "entry"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    EXECUTIVE = "executive"


@dataclass
class ProfessionalPositioning:
    """The core professional identity statement."""
    one_liner: str                    # "Senior Backend Engineer specializing in distributed systems and payments infrastructure"
    narrative_angle: str              # "Domain expert in fintech payments, leading with 8 years of Python/SQL depth"
    unique_signals: List[str] = field(default_factory=list)  # Niche, unusual combo, pivot, methodology
    target_role_alignment: str = ""   # How this positions for the target role
    evidence_ids: List[str] = field(default_factory=list)    # Supporting evidence


@dataclass
class SectionStrategy:
    """Strategy for a specific CV section."""
    section_name: str
    priority: int                      # 1 = highest, determines order
    depth: str                         # "full" | "condensed" | "minimal" | "exclude"
    focus_areas: List[str] = field(default_factory=list)     # What to emphasize
    evidence_ids: List[str] = field(default_factory=list)    # Evidence to draw from
    target_bullet_count: Optional[int] = None
    special_instructions: str = ""


@dataclass
class WritingStrategy:
    """Overall writing strategy for the CV."""
    profession_family: ProfessionFamily
    seniority_tier: SeniorityTier
    tone: str                          # "strategic", "technical", "achievement", "leadership", "academic"
    verb_style: str                    # "concrete", "varied", "leadership", "technical"
    metric_philosophy: str             # "selective", "evidence_only", "qualitative_when_missing"
    keyword_approach: str              # "natural_integration", "strategic_placement", "minimal"
    narrative_voice: str               # "first_person_implied", "third_person", "action_oriented"


@dataclass
class ContentStrategy:
    """Complete content strategy for CV generation."""
    professional_positioning: ProfessionalPositioning
    writing_strategy: WritingStrategy
    section_strategies: List[SectionStrategy] = field(default_factory=list)
    prioritized_evidence_ids: List[str] = field(default_factory=list)
    omitted_evidence_ids: List[str] = field(default_factory=list)
    gaps_bridged: List[str] = field(default_factory=list)       # How gaps are addressed
    key_decisions: List[str] = field(default_factory=list)      # Human-readable rationale
    template_key: str = "modern_professional"
    generated_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())


class ContentStrategyEngine:
    """Creates a content strategy from evidence profile and job analysis."""

    def __init__(self):
        self.profession_strategies = self._load_profession_strategies()

    def _load_profession_strategies(self) -> Dict:
        """Load profession-specific writing strategies.
        
        Returns a mapping of profession family to strategy configuration.
        This can be extended with more sophisticated strategy loading in the future.
        """
        return {
            ProfessionFamily.SOFTWARE_ENGINEERING: {
                "default_tone": "technical",
                "default_verb_style": "concrete",
                "metric_philosophy": "evidence_only",
            },
            ProfessionFamily.DATA_SCIENCE_AI: {
                "default_tone": "technical",
                "default_verb_style": "concrete",
                "metric_philosophy": "selective",
            },
            ProfessionFamily.PRODUCT_MANAGEMENT: {
                "default_tone": "strategic",
                "default_verb_style": "leadership",
                "metric_philosophy": "selective",
            },
            ProfessionFamily.EXECUTIVE_LEADERSHIP: {
                "default_tone": "leadership",
                "default_verb_style": "leadership",
                "metric_philosophy": "evidence_only",
            },
            ProfessionFamily.PROJECT_MANAGEMENT: {
                "default_tone": "achievement",
                "default_verb_style": "varied",
                "metric_philosophy": "selective",
            },
            ProfessionFamily.ACADEMIC_RESEARCH: {
                "default_tone": "academic",
                "default_verb_style": "technical",
                "metric_philosophy": "evidence_only",
            },
        }

    def create_strategy(
        self,
        evidence_profile: "CandidateEvidenceProfile",
        job_analysis: Optional[JobAnalysis] = None,
        preferences: Optional[Dict[str, Any]] = None,
    ) -> ContentStrategy:
        """Generate complete content strategy."""

        # 1. Determine profession family
        profession = self._determine_profession(evidence_profile, job_analysis)

        # 2. Determine seniority tier
        seniority = self._determine_seniority(evidence_profile)

        # 3. Create professional positioning
        positioning = self._create_positioning(evidence_profile, job_analysis, profession, seniority)

        # 4. Determine writing strategy
        writing_strategy = self._create_writing_strategy(profession, seniority, job_analysis)

        # 5. Create section strategies
        section_strategies = self._create_section_strategies(
            evidence_profile, job_analysis, profession, seniority
        )

        # 5. Prioritize evidence
        prioritized, omitted = self._prioritize_evidence(
            evidence_profile, job_analysis, profession
        )

        # 6. Identify gaps bridged
        gaps = self._identify_gaps_bridged(evidence_profile, job_analysis, profession)

        # 7. Select template
        template_key = self._select_template(profession, seniority, preferences)

        # 8. Generate key decisions rationale
        key_decisions = self._generate_key_decisions(
            profession, seniority, positioning, section_strategies, gaps
        )

        return ContentStrategy(
            professional_positioning=positioning,
            writing_strategy=writing_strategy,
            section_strategies=section_strategies,
            prioritized_evidence_ids=prioritized,
            omitted_evidence_ids=omitted,
            gaps_bridged=gaps,
            key_decisions=key_decisions,
            template_key=template_key,
        )

    def _determine_profession(
        self,
        evidence: "CandidateEvidenceProfile",
        job: Optional[JobAnalysis],
    ) -> ProfessionFamily:
        """Infer profession family from evidence and target job."""

        # Check job title first
        if job and job.title:
            title_lower = job.title.lower()
            if any(kw in title_lower for kw in ["software", "engineer", "developer", "programmer", "sde", "swe"]):
                return ProfessionFamily.SOFTWARE_ENGINEERING
            if any(kw in title_lower for kw in ["data scientist", "ml engineer", "machine learning", "ai engineer"]):
                return ProfessionFamily.DATA_SCIENCE_AI
            if any(kw in title_lower for kw in ["devops", "site reliability", "sre", "platform engineer", "cloud engineer"]):
                return ProfessionFamily.DEVOPS_CLOUD
            if any(kw in title_lower for kw in ["product manager", "pm ", "product owner"]):
                return ProfessionFamily.PRODUCT_MANAGEMENT
            if any(kw in title_lower for kw in ["project manager", "program manager", "scrum master"]):
                return ProfessionFamily.PROJECT_MANAGEMENT
            if any(kw in title_lower for kw in ["designer", "ux", "ui", "user experience", "product designer"]):
                return ProfessionFamily.DESIGN_UX
            if any(kw in title_lower for kw in ["marketing", "growth", "seo", "content", "brand"]):
                return ProfessionFamily.MARKETING_GROWTH
            if any(kw in title_lower for kw in ["sales", "account executive", "business development", "bd "]):
                return ProfessionFamily.SALES_BD
            if any(kw in title_lower for kw in ["finance", "accountant", "financial analyst", "controller"]):
                return ProfessionFamily.FINANCE_ACCOUNTING
            if any(kw in title_lower for kw in ["hr", "human resources", "talent", "recruiter", "people operations"]):
                return ProfessionFamily.HR_TALENT
            if any(kw in title_lower for kw in ["operations", "operations manager", "coo", "chief operating"]):
                return ProfessionFamily.OPERATIONS
            if any(kw in title_lower for kw in ["director", "vp ", "vice president", "head of", "chief ", "cto", "ceo"]):
                return ProfessionFamily.EXECUTIVE_LEADERSHIP
            if any(kw in title_lower for kw in ["researcher", "scientist", "phd", "postdoc", "professor", "academic"]):
                return ProfessionFamily.ACADEMIC_RESEARCH

        # Infer from evidence
        skills = [e.payload.get("skill", "").lower() for e in evidence.get_verified_evidence()
                  if e.category.value == "skill" and e.payload.get("type") == "technical"]
        skills_text = " ".join(skills)

        exp_titles = [e.payload.get("title", "").lower() for e in evidence.get_verified_evidence()
                      if e.category.value == "employment"]
        titles_text = " ".join(exp_titles)

        combined = skills_text + " " + titles_text

        # Software engineering indicators
        if any(kw in combined for kw in ["python", "java", "javascript", "react", "node", "aws", "docker", "kubernetes",
                                          "sql", "api", "microservice", "backend", "frontend", "fullstack", "git", "ci/cd"]):
            return ProfessionFamily.SOFTWARE_ENGINEERING

        # Data science
        if any(kw in combined for kw in ["machine learning", "tensorflow", "pytorch", "pandas", "numpy", "sql",
                                          "analytics", "model", "training", "inference", "feature", "experiment"]):
            return ProfessionFamily.DATA_SCIENCE_AI

        # DevOps/Cloud
        if any(kw in combined for kw in ["kubernetes", "docker", "terraform", "ansible", "aws", "gcp", "azure",
                                          "ci/cd", "jenkins", "github actions", "gitlab", "monitoring", "prometheus"]):
            return ProfessionFamily.DEVOPS_CLOUD

        # Product management
        if any(kw in combined for kw in ["product", "roadmap", "stakeholder", "user story", "backlog", "jira",
                                          "analytics", "a/b test", "launch", "strategy"]):
            return ProfessionFamily.PRODUCT_MANAGEMENT

        # Design
        if any(kw in combined for kw in ["figma", "sketch", "adobe", "ux", "ui", "design system", "prototyp",
                                          "user research", "wireframe", "visual design"]):
            return ProfessionFamily.DESIGN_UX

        # Finance
        if any(kw in combined for kw in ["accounting", "financial", "audit", "tax", "gaap", "ifrs", "budget",
                                          "forecast", "variance", "reconciliation", "cpa", "acca"]):
            return ProfessionFamily.FINANCE_ACCOUNTING

        # HR
        if any(kw in combined for kw in ["recruit", "talent", "hr", "human resources", "onboard", "employee relations",
                                          "performance", "compensation", "benefits", "workday", "ats"]):
            return ProfessionFamily.HR_TALENT

        # Marketing
        if any(kw in combined for kw in ["marketing", "seo", "sem", "content", "campaign", "social media", "brand",
                                          "growth", "conversion", "analytics", "google ads", "meta ads"]):
            return ProfessionFamily.MARKETING_GROWTH

        return ProfessionFamily.GENERAL

    def _determine_seniority(self, evidence: "CandidateEvidenceProfile") -> SeniorityTier:
        """Determine seniority tier from evidence."""
        # Years of experience from profile
        years = evidence.professional_identity.get("years_of_experience", 0)
        if isinstance(years, str):
            try:
                years = int(years)
            except ValueError:
                years = 0

        # Check titles for seniority indicators
        exp_evidence = evidence.get_verified_evidence()
        titles = []
        for e in exp_evidence:
            if e.category.value == "employment":
                title = e.payload.get("title", "").lower()
                if title:
                    titles.append(title)

        titles_text = " ".join(titles)

        executive_keywords = ["chief", "cto", "ceo", "cfo", "vp ", "vice president", "director", "head of"]
        lead_keywords = ["lead", "principal", "staff", "architect", "manager"]
        senior_keywords = ["senior", "sr.", "principal"]

        if any(kw in titles_text for kw in executive_keywords) or years >= 12:
            return SeniorityTier.EXECUTIVE
        if any(kw in titles_text for kw in lead_keywords) or years > 8:
            return SeniorityTier.LEAD
        if any(kw in titles_text for kw in senior_keywords) or years >= 5:
            return SeniorityTier.SENIOR
        if years >= 3:
            return SeniorityTier.MID
        if years >= 1:
            return SeniorityTier.JUNIOR
        return SeniorityTier.ENTRY

    def _create_positioning(
        self,
        evidence: "CandidateEvidenceProfile",
        job: Optional[JobAnalysis],
        profession: ProfessionFamily,
        seniority: SeniorityTier,
    ) -> ProfessionalPositioning:
        """Create the core professional positioning statement."""

        # Gather key evidence
        exp_evidence = evidence.get_verified_evidence(EvidenceCategory.EMPLOYMENT)
        skill_evidence = evidence.get_verified_evidence(EvidenceCategory.SKILL)
        technical_skills = [e.payload.get("skill", "") for e in skill_evidence
                           if e.payload.get("type") == "technical"]
        top_skills = technical_skills[:5]

        # Get most recent/relevant role
        current_role = None
        if exp_evidence:
            current_role = exp_evidence[0].payload

        # Build one-liner
        title = evidence.professional_identity.get("professional_title") or evidence.professional_identity.get("desired_position") or ""
        years = evidence.professional_identity.get("years_of_experience", 0)

        # Profession-specific positioning templates
        if profession == ProfessionFamily.SOFTWARE_ENGINEERING:
            domain = self._extract_domain(evidence)
            one_liner = f"{title or 'Software Engineer'} specializing in {domain}"
            narrative = f"{years} years building {domain} systems, most recently at the intersection of {', '.join(top_skills[:3])}"
        elif profession == ProfessionFamily.DATA_SCIENCE_AI:
            domain = self._extract_domain(evidence)
            one_liner = f"{title or 'Data Scientist'} focused on {domain}"
            narrative = f"{years} years developing {domain} models and pipelines using {', '.join(top_skills[:3])}"
        elif profession == ProfessionFamily.PRODUCT_MANAGEMENT:
            domain = self._extract_domain(evidence)
            one_liner = f"{title or 'Product Manager'} driving {domain} products"
            narrative = f"{years} years leading {domain} product strategy from discovery through launch"
        elif profession == ProfessionFamily.EXECUTIVE_LEADERSHIP:
            one_liner = f"{title or 'Technology Executive'} leading {self._extract_domain(evidence)} organizations"
            narrative = f"{years} years scaling engineering teams and delivering business outcomes through technology strategy"
        elif profession == ProfessionFamily.PROJECT_MANAGEMENT:
            one_liner = f"{title or 'Project Manager'} delivering complex {self._extract_domain(evidence)} initiatives"
            narrative = f"{years} years managing cross-functional programs with {', '.join(top_skills[:3])} expertise"
        else:
            one_liner = title or "Experienced Professional"
            narrative = f"{years} years of experience in {', '.join(top_skills[:3])} with a track record of delivery"

        # Unique signals
        unique_signals = self._identify_unique_signals(evidence, profession)

        # Target role alignment
        target_alignment = ""
        if job:
            target_alignment = f"Positioned for {job.title} at {job.company} by emphasizing {', '.join(job.must_have_keywords[:3])}"

        return ProfessionalPositioning(
            one_liner=one_liner,
            narrative_angle=narrative,
            unique_signals=unique_signals,
            target_role_alignment=target_alignment,
            evidence_ids=[e.evidence_id for e in exp_evidence[:3] + skill_evidence[:5]],
        )

    def _extract_domain(self, evidence: "CandidateEvidenceProfile") -> str:
        """Extract industry domain from experience."""
        domains = []
        for e in evidence.get_verified_evidence(EvidenceCategory.EMPLOYMENT):
            # Could extract from company name or description
            pass
        if domains:
            return domains[0]
        return "technology"

    def _identify_unique_signals(self, evidence: "CandidateEvidenceProfile", profession: ProfessionFamily) -> List[str]:
        """Identify what makes this candidate unique."""
        signals = []

        # Unusual skill combinations
        skills = [e.payload.get("skill", "").lower() for e in evidence.get_verified_evidence(EvidenceCategory.SKILL)]
        if "python" in skills and "sql" in skills and "finance" in " ".join(skills):
            signals.append("Rare combination of Python/SQL depth with finance domain expertise")
        if "kubernetes" in skills and "ml" in " ".join(skills):
            signals.append("ML engineering with production Kubernetes experience")

        # Career pivots
        exp_evidence = evidence.get_verified_evidence(EvidenceCategory.EMPLOYMENT)
        if len(exp_evidence) >= 2:
            titles = [e.payload.get("title", "").lower() for e in exp_evidence]
            # Check for significant role change
            if any("engineer" in t for t in titles) and any("manager" in t or "lead" in t for t in titles):
                signals.append("Transitioned from engineering to technical leadership")

        # Niche expertise
        if profession == ProfessionFamily.DATA_SCIENCE_AI:
            if any("nlp" in s or "computer vision" in s or "reinforcement learning" in s for s in skills):
                signals.append("Specialized in advanced ML subfield")

        return signals[:3]

    def _create_writing_strategy(
        self,
        profession: ProfessionFamily,
        seniority: SeniorityTier,
        job: Optional[JobAnalysis],
    ) -> WritingStrategy:
        """Create the writing strategy."""

        # Profession-specific strategies
        strategy_map = {
            ProfessionFamily.SOFTWARE_ENGINEERING: WritingStrategy(
                profession_family=profession,
                seniority_tier=seniority,
                tone="technical",
                verb_style="concrete",
                metric_philosophy="evidence_only",
                keyword_approach="natural_integration",
                narrative_voice="action_oriented",
            ),
            ProfessionFamily.DATA_SCIENCE_AI: WritingStrategy(
                profession_family=profession,
                seniority_tier=seniority,
                tone="technical",
                verb_style="concrete",
                metric_philosophy="selective",
                keyword_approach="strategic_placement",
                narrative_voice="action_oriented",
            ),
            ProfessionFamily.PRODUCT_MANAGEMENT: WritingStrategy(
                profession_family=profession,
                seniority_tier=seniority,
                tone="strategic",
                verb_style="leadership",
                metric_philosophy="selective",
                keyword_approach="natural_integration",
                narrative_voice="first_person_implied",
            ),
            ProfessionFamily.EXECUTIVE_LEADERSHIP: WritingStrategy(
                profession_family=profession,
                seniority_tier=seniority,
                tone="leadership",
                verb_style="leadership",
                metric_philosophy="evidence_only",
                keyword_approach="minimal",
                narrative_voice="third_person",
            ),
            ProfessionFamily.PROJECT_MANAGEMENT: WritingStrategy(
                profession_family=profession,
                seniority_tier=seniority,
                tone="achievement",
                verb_style="varied",
                metric_philosophy="selective",
                keyword_approach="natural_integration",
                narrative_voice="action_oriented",
            ),
            ProfessionFamily.ACADEMIC_RESEARCH: WritingStrategy(
                profession_family=profession,
                seniority_tier=seniority,
                tone="academic",
                verb_style="technical",
                metric_philosophy="evidence_only",
                keyword_approach="minimal",
                narrative_voice="third_person",
            ),
        }

        base = strategy_map.get(profession, WritingStrategy(
            profession_family=profession,
            seniority_tier=seniority,
            tone="professional",
            verb_style="concrete",
            metric_philosophy="evidence_only",
            keyword_approach="natural_integration",
            narrative_voice="action_oriented",
        ))

        # Seniority adjustments
        if seniority == SeniorityTier.ENTRY:
            base.metric_philosophy = "qualitative_when_missing"
            base.verb_style = "concrete"
        elif seniority in (SeniorityTier.LEAD, SeniorityTier.EXECUTIVE):
            base.tone = "leadership"
            base.verb_style = "leadership"

        return base

    def _create_section_strategies(
        self,
        evidence: "CandidateEvidenceProfile",
        job: Optional[JobAnalysis],
        profession: ProfessionFamily,
        seniority: SeniorityTier,
    ) -> List[SectionStrategy]:
        """Create section-specific strategies."""

        strategies = []

        # Professional Summary - always first
        strategies.append(SectionStrategy(
            section_name="professional_summary",
            priority=1,
            depth="full",
            focus_areas=["positioning", "unique_signals", "target_alignment"],
            evidence_ids=[e.evidence_id for e in evidence.get_verified_evidence(EvidenceCategory.EMPLOYMENT)[:2] +
                         evidence.get_verified_evidence(EvidenceCategory.SKILL)[:3]],
            special_instructions="No company names. 3-5 sentences. Specific positioning. Unique signal.",
        ))

        # Work Experience - core section
        exp_count = len(evidence.get_verified_evidence(EvidenceCategory.EMPLOYMENT))
        if job:
            # Order by relevance to job
            strategies.append(SectionStrategy(
                section_name="professional_experience",
                priority=2,
                depth="full",
                focus_areas=["relevance_to_job", "achievements", "technologies", "scale"],
                target_bullet_count=5 if exp_count <= 3 else 4,
                special_instructions="All roles included. Order by job relevance. Vary openings. Metrics only where evidenced.",
            ))
        else:
            strategies.append(SectionStrategy(
                section_name="professional_experience",
                priority=2,
                depth="full",
                focus_areas=["progression", "achievements", "leadership", "technologies"],
                target_bullet_count=4,
                special_instructions="All roles included. Reverse chronological. Emphasize progression.",
            ))

        # Technical Skills
        skill_count = len(evidence.get_verified_evidence(EvidenceCategory.SKILL))
        if skill_count > 0:
            strategies.append(SectionStrategy(
                section_name="technical_skills",
                priority=3 if job else 4,
                depth="full",
                focus_areas=["job_relevant_first", "categorized", "exact_format"],
                evidence_ids=[e.evidence_id for e in evidence.get_verified_evidence(EvidenceCategory.SKILL)],
                special_instructions="12-20 skills. Categorized. Job-relevant first. Exact format from job posting.",
            ))

        # Education
        edu_count = len(evidence.get_verified_evidence(EvidenceCategory.EDUCATION))
        if edu_count > 0:
            priority = 3 if seniority == SeniorityTier.ENTRY else 5
            strategies.append(SectionStrategy(
                section_name="education",
                priority=priority,
                depth="full" if seniority == SeniorityTier.ENTRY else "condensed",
                focus_areas=["relevant_coursework"] if seniority == SeniorityTier.ENTRY else ["degree", "institution"],
                special_instructions="Highest/most relevant first. GPA only if 3.5+. Include honors.",
            ))

        # Certifications
        cert_count = len(evidence.get_verified_evidence(EvidenceCategory.CERTIFICATION))
        if cert_count > 0:
            strategies.append(SectionStrategy(
                section_name="certifications",
                priority=4 if job else 6,
                depth="full",
                focus_areas=["job_relevant_first"],
                special_instructions="Job-relevant first. Include issuer, date, credential ID.",
            ))

        # Projects
        proj_count = len(evidence.get_verified_evidence(EvidenceCategory.PROJECT))
        if proj_count > 0:
            strategies.append(SectionStrategy(
                section_name="projects",
                priority=4 if profession in (ProfessionFamily.SOFTWARE_ENGINEERING, ProfessionFamily.DATA_SCIENCE_AI) else 6,
                depth="full" if seniority in (SeniorityTier.ENTRY, SeniorityTier.JUNIOR) else "condensed",
                focus_areas=["technologies", "impact", "job_relevance"],
                special_instructions="Order by relevance. Quantify impact where possible.",
            ))

        # Publications (academic)
        pub_count = len(evidence.get_verified_evidence(EvidenceCategory.PUBLICATION))
        if pub_count > 0:
            strategies.append(SectionStrategy(
                section_name="publications",
                priority=3,
                depth="full",
                focus_areas=["venue", "impact", "relevance"],
                special_instructions="Reverse chronological. Include venue, citations if notable.",
            ))

        # Awards
        award_count = len(evidence.get_verified_evidence(EvidenceCategory.AWARD))
        if award_count > 0:
            strategies.append(SectionStrategy(
                section_name="awards",
                priority=6,
                depth="condensed",
                focus_areas=["prestige", "relevance"],
                special_instructions="Include context for external awards.",
            ))

        # Languages
        lang_count = len(evidence.get_verified_evidence(EvidenceCategory.LANGUAGE))
        if lang_count > 0:
            strategies.append(SectionStrategy(
                section_name="languages",
                priority=7,
                depth="minimal",
                special_instructions="List with proficiency level.",
            ))

        # Volunteer
        vol_count = len(evidence.get_verified_evidence(EvidenceCategory.VOLUNTEER))
        if vol_count > 0 and seniority in (SeniorityTier.ENTRY, SeniorityTier.JUNIOR):
            strategies.append(SectionStrategy(
                section_name="volunteer",
                priority=6,
                depth="condensed",
                focus_areas=["leadership", "relevance"],
                special_instructions="Include only if demonstrates relevant skills or leadership.",
            ))

        # Sort by priority
        strategies.sort(key=lambda s: s.priority)
        return strategies

    def _prioritize_evidence(
        self,
        evidence: "CandidateEvidenceProfile",
        job: Optional[JobAnalysis],
        profession: ProfessionFamily,
    ) -> tuple[List[str], List[str]]:
        """Determine which evidence to prioritize and which to omit."""

        prioritized = []
        omitted = []

        if job:
            # Prioritize evidence matching job requirements
            job_skills = set(job.must_have_keywords + job.should_have_keywords)
            job_tech = set(job.core_tech_stack + job.peripheral_tech_stack)

            for e in evidence.evidence_sources:
                if e.category.value == "skill":
                    skill = e.payload.get("skill", "").lower()
                    if skill in job_skills or skill in job_tech:
                        prioritized.append(e.evidence_id)
                    elif e.status == EvidenceStatus.INFERRED and skill not in job_skills:
                        omitted.append(e.evidence_id)
                elif e.category.value == "employment":
                    # Check if role technologies match
                    techs = [t.lower() for t in e.payload.get("technologies", [])]
                    if any(t in job_tech for t in techs):
                        prioritized.append(e.evidence_id)
                    else:
                        # Still include but lower priority
                        pass

        # Always prioritize verified employment
        for e in evidence.get_verified_evidence(EvidenceCategory.EMPLOYMENT):
            if e.evidence_id not in prioritized:
                prioritized.append(e.evidence_id)

        return prioritized, omitted

    def _identify_gaps_bridged(
        self,
        evidence: "CandidateEvidenceProfile",
        job: Optional[JobAnalysis],
        profession: ProfessionFamily,
    ) -> List[str]:
        """Identify how gaps between candidate and job are addressed."""
        gaps = []

        if not job:
            return gaps

        # Skill gaps
        candidate_skills = set()
        for e in evidence.get_verified_evidence(EvidenceCategory.SKILL):
            skill = e.payload.get("skill", "").lower()
            if skill:
                candidate_skills.add(skill)

        missing_must = [s for s in job.must_have_keywords if s.lower() not in candidate_skills]
        missing_should = [s for s in job.should_have_keywords if s.lower() not in candidate_skills]

        if missing_must:
            gaps.append(f"Bridged {len(missing_must)} must-have skill gaps by emphasizing transferable {profession.value} experience")
        if missing_should:
            gaps.append(f"Addressed {len(missing_should)} should-have gaps through project highlights and related technologies")

        # Experience gaps
        if job.years_experience_min:
            candidate_years = evidence.professional_identity.get("years_of_experience", 0)
            if isinstance(candidate_years, str):
                try:
                    candidate_years = int(candidate_years)
                except ValueError:
                    candidate_years = 0

            if candidate_years < job.years_experience_min:
                gap = job.years_experience_min - candidate_years
                gaps.append(f"Bridged {gap}-year experience gap by emphasizing depth of relevant achievements and scope of responsibility")

        return gaps

    def _select_template(
        self,
        profession: ProfessionFamily,
        seniority: SeniorityTier,
        preferences: Optional[Dict[str, Any]],
    ) -> str:
        """Select the best template for the candidate."""

        # User preference overrides
        if preferences and preferences.get("preferred_template_key"):
            return preferences["preferred_template_key"]

        # Profession + seniority mapping
        template_map = {
            (ProfessionFamily.EXECUTIVE_LEADERSHIP, SeniorityTier.EXECUTIVE): "executive",
            (ProfessionFamily.EXECUTIVE_LEADERSHIP, SeniorityTier.LEAD): "executive",
            (ProfessionFamily.SOFTWARE_ENGINEERING, SeniorityTier.SENIOR): "technical",
            (ProfessionFamily.SOFTWARE_ENGINEERING, SeniorityTier.LEAD): "technical",
            (ProfessionFamily.DATA_SCIENCE_AI, SeniorityTier.SENIOR): "technical",
            (ProfessionFamily.DATA_SCIENCE_AI, SeniorityTier.LEAD): "technical",
            (ProfessionFamily.DEVOPS_CLOUD, SeniorityTier.SENIOR): "technical",
            (ProfessionFamily.PRODUCT_MANAGEMENT, SeniorityTier.SENIOR): "modern_professional",
            (ProfessionFamily.PROJECT_MANAGEMENT, SeniorityTier.SENIOR): "modern_professional",
            (ProfessionFamily.ACADEMIC_RESEARCH, SeniorityTier.SENIOR): "academic_research",
            (ProfessionFamily.ACADEMIC_RESEARCH, SeniorityTier.LEAD): "academic_research",
            (SeniorityTier.ENTRY,): "graduate",
            (SeniorityTier.JUNIOR,): "modern_professional",
        }

        for key, template in template_map.items():
            if isinstance(key, tuple):
                if profession == key[0] and seniority == key[1]:
                    return template
            elif seniority == key[0]:
                return template

        return "modern_professional"

    def _generate_key_decisions(
        self,
        profession: ProfessionFamily,
        seniority: SeniorityTier,
        positioning: ProfessionalPositioning,
        sections: List[SectionStrategy],
        gaps: List[str],
    ) -> List[str]:
        """Generate human-readable rationale for key decisions."""
        decisions = []

        decisions.append(f"Professional identity: {positioning.one_liner}")
        decisions.append(f"Narrative angle: {positioning.narrative_angle}")

        if positioning.unique_signals:
            decisions.append(f"Unique signals highlighted: {'; '.join(positioning.unique_signals)}")

        # Section ordering
        section_names = [s.section_name for s in sections[:5]]
        decisions.append(f"Section priority order: {', '.join(section_names)}")

        # Depth decisions
        for s in sections:
            if s.depth != "full":
                decisions.append(f"{s.section_name}: {s.depth} depth ({s.special_instructions[:50]}...)")

        # Gap bridging
        for gap in gaps:
            decisions.append(f"Gap bridged: {gap}")

        # Writing strategy
        decisions.append(f"Tone: {profession.value} / {seniority.value} — {sections[0].special_instructions[:80] if sections else 'standard'}")

        return decisions


def create_content_strategy(
    evidence_profile: "CandidateEvidenceProfile",
    job_analysis: Optional[JobAnalysis] = None,
    preferences: Optional[Dict[str, Any]] = None,
) -> ContentStrategy:
    """Convenience function to create content strategy."""
    engine = ContentStrategyEngine()
    return engine.create_strategy(evidence_profile, job_analysis, preferences)