"""Job Requirement Analyzer

Deep analysis of job postings to extract structured requirements, responsibilities,
success criteria, and cultural signals for intelligent CV tailoring.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Set
from enum import Enum
import re

from src.services.resume_intelligence.taxonomy import HARD_SKILL_INDEX, SOFT_SKILL_INDEX, canonical_variants
from src.services.resume_intelligence.text import normalize_phrase, find_phrase_spans, count_phrase


class SeniorityLevel(str, Enum):
    INTERN = "intern"
    ENTRY = "entry"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    PRINCIPAL = "principal"
    MANAGER = "manager"
    DIRECTOR = "director"
    EXECUTIVE = "executive"


class RequirementPriority(str, Enum):
    MUST_HAVE = "must_have"
    SHOULD_HAVE = "should_have"
    NICE_TO_HAVE = "nice_to_have"


@dataclass
class JobResponsibility:
    """A single responsibility extracted from the job description."""
    text: str
    category: str                    # e.g., "development", "management", "analysis", "communication"
    priority: RequirementPriority
    implied_skills: List[str] = field(default_factory=list)
    success_indicators: List[str] = field(default_factory=list)  # How success in this responsibility is measured
    frequency_mentions: int = 1


@dataclass
class JobRequirement:
    """A specific requirement (skill, experience, qualification)."""
    text: str
    category: str                    # "hard_skill", "soft_skill", "experience", "education", "certification", "other"
    priority: RequirementPriority
    canonical_form: str              # Normalized form for matching
    variants: List[str] = field(default_factory=list)
    years_required: Optional[int] = None
    context: str = ""                # Surrounding text for context


@dataclass
class SuccessCriteria:
    """Measurable success criteria for the role."""
    metric: str                      # e.g., "deployment frequency", "bug resolution time"
    target: str                      # e.g., "daily deployments", "< 4 hours"
    timeframe: str = ""              # e.g., "first 90 days", "quarterly"
    weight: float = 1.0              # Relative importance


@dataclass
class TeamContext:
    """Information about the team and reporting structure."""
    team_size: Optional[int] = None
    team_structure: str = ""         # e.g., "cross-functional", "feature teams", "platform team"
    reports_to: str = ""             # e.g., "Engineering Manager", "CTO"
    direct_reports: Optional[int] = None
    collaboration_model: str = ""    # e.g., "agile/scrum", "kanban", "waterfall"


@dataclass
class CultureSignals:
    """Cultural and values signals from the job posting."""
    values: List[str] = field(default_factory=list)       # e.g., "ownership", "transparency", "innovation"
    work_style: List[str] = field(default_factory=list)   # e.g., "remote-first", "async communication", "fast-paced"
    benefits: List[str] = field(default_factory=list)
    red_flags: List[str] = field(default_factory=list)    # e.g., "wear many hats", "fast-paced environment"


@dataclass
class JobAnalysis:
    """Complete structured analysis of a job posting."""
    # Basic info
    title: str
    company: str
    location: str
    employment_type: str
    seniority_level: SeniorityLevel
    years_experience_min: Optional[int]
    years_experience_max: Optional[int]

    # Structured requirements
    responsibilities: List[JobResponsibility] = field(default_factory=list)
    requirements: List[JobRequirement] = field(default_factory=list)
    success_criteria: List[SuccessCriteria] = field(default_factory=list)

    # Context
    team_context: TeamContext = field(default_factory=TeamContext)
    culture_signals: CultureSignals = field(default_factory=CultureSignals)

    # Keywords for matching
    must_have_keywords: List[str] = field(default_factory=list)
    should_have_keywords: List[str] = field(default_factory=list)
    nice_to_have_keywords: List[str] = field(default_factory=list)

    # Tech stack priority
    core_tech_stack: List[str] = field(default_factory=list)      # Must have
    peripheral_tech_stack: List[str] = field(default_factory=list) # Nice to have

    # Metadata
    raw_text: str = ""
    analyzed_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    confidence: float = 0.0  # Overall analysis confidence

    def get_priority_requirements(self, priority: RequirementPriority) -> List[JobRequirement]:
        return [r for r in self.requirements if r.priority == priority]

    def get_all_keywords(self) -> List[str]:
        return self.must_have_keywords + self.should_have_keywords + self.nice_to_have_keywords


class JobRequirementAnalyzer:
    """Analyzes job postings to extract structured requirements and context."""

    # Patterns for extracting structured information
    RESPONSIBILITY_PATTERNS = [
        r"(?:you will|responsible for|duties include|key responsibilities|what you'?ll do|role responsibilities)[:\s](.+?)(?:\n\s*\n|\n[A-Z][a-z]+:|$)",
        r"(?:the role involves|this position will|the successful candidate will)[:\s](.+?)(?:\n\s*\n|\n[A-Z][a-z]+:|$)",
    ]

    REQUIREMENT_PATTERNS = [
        r"(?:requirements|qualifications|what you need|must have|required)[:\s](.+?)(?:\n\s*\n|\n[A-Z][a-z]+:|$)",
        r"(?:preferred|nice to have|bonus|plus)[:\s](.+?)(?:\n\s*\n|\n[A-Z][a-z]+:|$)",
    ]

    YEARS_EXPERIENCE_PATTERN = re.compile(
        r"(\d+)[\+\-\s]*(?:years?|yrs?)\s*(?:of\s+)?(?:experience|exp)",
        re.IGNORECASE
    )

    SENIORITY_KEYWORDS = {
        SeniorityLevel.INTERN: ["intern", "internship", "trainee", "co-op"],
        SeniorityLevel.ENTRY: ["entry.level", "entry.level", "junior", "graduate", "new grad", "0.2 years"],
        SeniorityLevel.JUNIOR: ["junior", "jr\\.", "associate", "1.3 years"],
        SeniorityLevel.MID: ["mid.level", "mid.level", "intermediate", "3.5 years"],
        SeniorityLevel.SENIOR: ["senior", "sr\\.", "lead", "principal", "staff", "5.8 years"],
        SeniorityLevel.LEAD: ["lead", "team lead", "technical lead", "tech lead"],
        SeniorityLevel.MANAGER: ["manager", "engineering manager", "development manager"],
        SeniorityLevel.DIRECTOR: ["director", "head of", "vp engineering", "vice president"],
        SeniorityLevel.EXECUTIVE: ["cto", "chief technology officer", "chief", "executive"],
    }

    SUCCESS_CRITERIA_PATTERNS = [
        r"(?:success|measured by|kpi|okr|target|goal|expectation)[:\s](.+?)(?:\n\s*\n|\n[A-Z][a-z]+:|$)",
        r"(?:you will be (?:measured|evaluated|assessed) (?:on|by))[:\s](.+?)(?:\n\s*\n|\n[A-Z][a-z]+:|$)",
    ]

    TEAM_CONTEXT_PATTERNS = [
        r"(?:team|report to|reports to|working with|collaborate with)[:\s](.+?)(?:\n\s*\n|\n[A-Z][a-z]+:|$)",
    ]

    CULTURE_PATTERNS = [
        r"(?:culture|values|we value|our values|we believe|we look for)[:\s](.+?)(?:\n\s*\n|\n[A-Z][a-z]+:|$)",
        r"(?:fast.paced|wear many hats|rockstar|ninja|guru|hustle|grind)",
    ]

    def __init__(self):
        self._skill_variants_cache: Dict[str, List[str]] = {}

    def analyze(self, job_text: str, job_metadata: Optional[Dict[str, Any]] = None) -> JobAnalysis:
        """Perform complete analysis of a job posting."""
        job_metadata = job_metadata or {}

        # Extract basic metadata
        title = job_metadata.get("title") or self._extract_title(job_text)
        company = job_metadata.get("company_name") or job_metadata.get("company") or self._extract_company(job_text)
        location = job_metadata.get("location") or self._extract_location(job_text)
        employment_type = job_metadata.get("employment_type") or self._extract_employment_type(job_text)

        # Extract years of experience
        years_min, years_max = self._extract_experience_range(job_text)
        if job_metadata.get("years_experience_min"):
            years_min = job_metadata["years_experience_min"]
        if job_metadata.get("years_experience_max"):
            years_max = job_metadata["years_experience_max"]

        # Determine seniority
        seniority = self._determine_seniority(job_text, title, years_min)

        # Extract responsibilities
        responsibilities = self._extract_responsibilities(job_text)

        # Extract requirements
        requirements = self._extract_requirements(job_text, job_metadata)

        # Extract success criteria
        success_criteria = self._extract_success_criteria(job_text)

        # Extract team context
        team_context = self._extract_team_context(job_text)

        # Extract culture signals
        culture_signals = self._extract_culture_signals(job_text)

        # Extract keywords by priority
        must_have, should_have, nice_to_have = self._categorize_keywords(requirements, job_text)

        # Extract tech stack
        core_stack, peripheral_stack = self._extract_tech_stack(job_text, requirements)

        # Calculate confidence
        confidence = self._calculate_confidence(
            responsibilities, requirements, success_criteria, team_context, culture_signals
        )

        return JobAnalysis(
            title=title,
            company=company,
            location=location,
            employment_type=employment_type,
            seniority_level=seniority,
            years_experience_min=years_min,
            years_experience_max=years_max,
            responsibilities=responsibilities,
            requirements=requirements,
            success_criteria=success_criteria,
            team_context=team_context,
            culture_signals=culture_signals,
            must_have_keywords=must_have,
            should_have_keywords=should_have,
            nice_to_have_keywords=nice_to_have,
            core_tech_stack=core_stack,
            peripheral_tech_stack=peripheral_stack,
            raw_text=job_text[:5000],  # Store truncated for reference
            confidence=confidence,
        )

    def _extract_title(self, text: str) -> str:
        """Extract job title from text."""
        # Look for title patterns at the beginning
        lines = text.split("\n")
        for line in lines[:5]:
            line = line.strip()
            if line and len(line) < 100 and not line.lower().startswith(("we ", "our ", "the ", "you ", "this ")):
                # Likely a title
                return line
        return "Position"

    def _extract_company(self, text: str) -> str:
        """Extract company name."""
        patterns = [
            r"(?:at|@)\s+([A-Z][a-zA-Z0-9\s&.\-]+?)(?:\s+is|\s+seeks|\s+looking|\n|$)",
            r"(?:company|organization):\s*([A-Z][a-zA-Z0-9\s&.\-]+)",
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1).strip()
        return "Company"

    def _extract_location(self, text: str) -> str:
        """Extract location."""
        patterns = [
            r"(?:location|based in|office in):\s*([A-Za-z\s,]+)",
            r"(?:remote|hybrid|on.site|on-site)",
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1).strip() if match.groups() else match.group(0).strip()
        return "Location not specified"

    def _extract_employment_type(self, text: str) -> str:
        """Extract employment type."""
        text_lower = text.lower()
        if "full.time" in text_lower or "full-time" in text_lower:
            return "full-time"
        if "part.time" in text_lower or "part-time" in text_lower:
            return "part-time"
        if "contract" in text_lower:
            return "contract"
        if "intern" in text_lower:
            return "internship"
        if "freelance" in text_lower:
            return "freelance"
        return "full-time"

    def _extract_experience_range(self, text: str) -> tuple[Optional[int], Optional[int]]:
        """Extract years of experience range."""
        matches = self.YEARS_EXPERIENCE_PATTERN.findall(text)
        years = [int(m) for m in matches if m.isdigit()]
        if not years:
            return None, None
        return min(years), max(years)

    def _determine_seniority(self, text: str, title: str, years_min: Optional[int]) -> SeniorityLevel:
        """Determine seniority level from text, title, and experience."""
        text_lower = (text + " " + title).lower()

        # Check explicit seniority keywords
        for level, keywords in self.SENIORITY_KEYWORDS.items():
            for kw in keywords:
                if re.search(rf"\b{re.escape(kw)}\b", text_lower):
                    return level

        # Infer from years
        if years_min is not None:
            if years_min <= 1:
                return SeniorityLevel.ENTRY
            elif years_min <= 3:
                return SeniorityLevel.JUNIOR
            elif years_min <= 5:
                return SeniorityLevel.MID
            elif years_min <= 8:
                return SeniorityLevel.SENIOR
            else:
                return SeniorityLevel.LEAD

        return SeniorityLevel.MID

    def _extract_responsibilities(self, text: str) -> List[JobResponsibility]:
        """Extract and categorize responsibilities."""
        responsibilities = []
        seen = set()

        for pattern in self.RESPONSIBILITY_PATTERNS:
            matches = re.finditer(pattern, text, re.IGNORECASE | re.DOTALL)
            for match in matches:
                content = match.group(1).strip()
                # Split into individual responsibilities
                items = self._split_responsibilities(content)
                for item in items:
                    normalized = normalize_phrase(item)
                    if normalized in seen or len(normalized) < 10:
                        continue
                    seen.add(normalized)

                    category = self._categorize_responsibility(item)
                    priority = self._assess_responsibility_priority(item, text)
                    implied_skills = self._extract_implied_skills(item)
                    success_indicators = self._extract_success_indicators(item)

                    responsibilities.append(JobResponsibility(
                        text=item.strip(),
                        category=category,
                        priority=priority,
                        implied_skills=implied_skills,
                        success_indicators=success_indicators,
                    ))

        return responsibilities[:15]  # Limit to top 15

    def _split_responsibilities(self, content: str) -> List[str]:
        """Split responsibility text into individual items."""
        # Split by bullet points, semicolons, or line breaks
        items = re.split(r"[\n•\-\*]\s*|;\s*", content)
        return [item.strip() for item in items if len(item.strip()) > 10]

    def _categorize_responsibility(self, text: str) -> str:
        """Categorize a responsibility by its focus area."""
        text_lower = text.lower()
        categories = {
            "development": ["develop", "build", "code", "program", "implement", "engineer", "architect", "design system"],
            "management": ["manage", "lead", "supervise", "oversee", "direct", "head", "coordinate"],
            "analysis": ["analyze", "research", "investigate", "evaluate", "assess", "model", "forecast"],
            "communication": ["communicate", "present", "write", "document", "collaborate", "stakeholder", "client"],
            "operations": ["operate", "maintain", "monitor", "deploy", "release", "infrastructure", "devops", "ci/cd"],
            "quality": ["test", "qa", "quality", "review", "audit", "validate", "verify", "debug"],
            "data": ["data", "sql", "query", "pipeline", "etl", "warehouse", "analytics", "ml", "machine learning"],
            "security": ["secure", "security", "compliance", "audit", "vulnerability", "penetration"],
            "product": ["product", "feature", "roadmap", "strategy", "requirements", "user story", "backlog"],
        }
        for category, keywords in categories.items():
            if any(kw in text_lower for kw in keywords):
                return category
        return "general"

    def _assess_responsibility_priority(self, text: str, full_text: str) -> RequirementPriority:
        """Assess priority based on language cues."""
        text_lower = text.lower()
        full_lower = full_text.lower()

        # Must-have indicators
        if any(kw in text_lower for kw in ["must", "required", "essential", "critical", "key", "primary", "core"]):
            return RequirementPriority.MUST_HAVE
        # Nice-to-have indicators
        if any(kw in text_lower for kw in ["nice", "bonus", "plus", "preferred", "optional", "desirable"]):
            return RequirementPriority.NICE_TO_HAVE

        # Count mentions in full text
        count = full_lower.count(normalize_phrase(text)[:30])
        if count >= 3:
            return RequirementPriority.MUST_HAVE
        elif count >= 2:
            return RequirementPriority.SHOULD_HAVE

        return RequirementPriority.SHOULD_HAVE

    def _extract_implied_skills(self, text: str) -> List[str]:
        """Extract skills implied by a responsibility."""
        skills = []
        text_lower = text.lower()

        # Hard skills from taxonomy
        for canonical in HARD_SKILL_INDEX:
            variants = canonical_variants({"hard": list(HARD_SKILL_INDEX.keys())}, canonical)
            for variant in variants:
                if count_phrase(text_lower, variant) > 0:
                    skills.append(canonical)
                    break

        return skills[:5]

    def _extract_success_indicators(self, text: str) -> List[str]:
        """Extract measurable success indicators from responsibility text."""
        indicators = []
        patterns = [
            r"(?:increase|decrease|improve|reduce|optimize|achieve|deliver)\s+([^,\.]+)",
            r"(\d+%|\d+x|\$\d+|[\d,]+\s*(?:users|customers|transactions|requests))",
        ]
        for pattern in patterns:
            matches = re.findall(pattern, text, re.IGNORECASE)
            indicators.extend(matches)
        return indicators[:5]

    def _extract_requirements(self, text: str, metadata: Dict[str, Any]) -> List[JobRequirement]:
        """Extract structured requirements."""
        requirements = []
        seen = set()

        # From metadata
        for skill in metadata.get("required_skills", []):
            req = self._create_requirement(skill, "hard_skill", RequirementPriority.MUST_HAVE)
            if req.canonical_form not in seen:
                seen.add(req.canonical_form)
                requirements.append(req)

        for skill in metadata.get("preferred_skills", []):
            req = self._create_requirement(skill, "hard_skill", RequirementPriority.SHOULD_HAVE)
            if req.canonical_form not in seen:
                seen.add(req.canonical_form)
                requirements.append(req)

        # From text patterns
        for pattern in self.REQUIREMENT_PATTERNS:
            matches = re.finditer(pattern, text, re.IGNORECASE | re.DOTALL)
            for match in matches:
                content = match.group(1).strip()
                items = self._split_requirements(content)
                for item in items:
                    normalized = normalize_phrase(item)
                    if normalized in seen or len(normalized) < 3:
                        continue
                    seen.add(normalized)

                    category, priority = self._classify_requirement(item, text)
                    req = self._create_requirement(item, category, priority)
                    if req.canonical_form not in seen:
                        seen.add(req.canonical_form)
                        requirements.append(req)

        return requirements

    def _split_requirements(self, content: str) -> List[str]:
        """Split requirement text into individual items."""
        items = re.split(r"[\n•\-\*]\s*|;\s*|\|\s*", content)
        return [item.strip() for item in items if len(item.strip()) > 3]

    def _classify_requirement(self, text: str, full_text: str) -> tuple[str, RequirementPriority]:
        """Classify a requirement by category and priority."""
        text_lower = text.lower()
        full_lower = full_text.lower()

        # Priority
        if any(kw in text_lower for kw in ["must", "required", "essential", "mandatory"]):
            priority = RequirementPriority.MUST_HAVE
        elif any(kw in text_lower for kw in ["preferred", "nice", "bonus", "plus", "desirable"]):
            priority = RequirementPriority.NICE_TO_HAVE
        else:
            priority = RequirementPriority.SHOULD_HAVE

        # Category
        if any(kw in text_lower for kw in ["year", "experience", "background", "history"]):
            category = "experience"
        elif any(kw in text_lower for kw in ["degree", "bachelor", "master", "phd", "education", "university"]):
            category = "education"
        elif any(kw in text_lower for kw in ["certif", "license", "credential", "accredit"]):
            category = "certification"
        elif any(kw in text_lower for kw in ["soft", "communication", "leadership", "teamwork", "interpersonal"]):
            category = "soft_skill"
        else:
            category = "hard_skill"

        return category, priority

    def _create_requirement(self, text: str, category: str, priority: RequirementPriority) -> JobRequirement:
        """Create a normalized JobRequirement."""
        normalized = normalize_phrase(text)
        variants = [text]
        canonical = normalized

        # Get canonical form from taxonomy
        if category == "hard_skill" and normalized in HARD_SKILL_INDEX:
            canonical = HARD_SKILL_INDEX[normalized]
            variants = canonical_variants({"hard": list(HARD_SKILL_INDEX.keys())}, canonical)
        elif category == "soft_skill" and normalized in SOFT_SKILL_INDEX:
            canonical = SOFT_SKILL_INDEX[normalized]
            variants = canonical_variants({"soft": list(SOFT_SKILL_INDEX.keys())}, canonical)

        years = None
        if category == "experience":
            match = re.search(r"(\d+)[\+\-\s]*years?", text)
            if match:
                years = int(match.group(1))

        return JobRequirement(
            text=text.strip(),
            category=category,
            priority=priority,
            canonical_form=canonical,
            variants=variants,
            years_required=years,
            context=text[:200],
        )

    def _extract_success_criteria(self, text: str) -> List[SuccessCriteria]:
        """Extract measurable success criteria."""
        criteria = []
        for pattern in self.SUCCESS_CRITERIA_PATTERNS:
            matches = re.finditer(pattern, text, re.IGNORECASE | re.DOTALL)
            for match in matches:
                content = match.group(1).strip()
                # Try to extract metric, target, timeframe
                metric_match = re.search(r"(increase|decrease|improve|reduce|achieve|deliver|maintain)\s+([^,\.]+)", content, re.IGNORECASE)
                target_match = re.search(r"(\d+%|\d+x|\$\d+|[\d,]+\s*(?:users|customers|transactions))", content)
                timeframe_match = re.search(r"(?:in|within|by)\s+(\d+\s*(?:days|weeks|months|quarters|years))", content, re.IGNORECASE)

                if metric_match:
                    criteria.append(SuccessCriteria(
                        metric=metric_match.group(2).strip(),
                        target=target_match.group(1) if target_match else "not specified",
                        timeframe=timeframe_match.group(1) if timeframe_match else "not specified",
                    ))
        return criteria[:8]

    def _extract_team_context(self, text: str) -> TeamContext:
        """Extract team and reporting context."""
        context = TeamContext()

        # Team size
        size_match = re.search(r"team of (\d+)|(\d+)[\-\s]?person team|(\d+)[\-\s]?member team", text, re.IGNORECASE)
        if size_match:
            for g in size_match.groups():
                if g and g.isdigit():
                    context.team_size = int(g)
                    break

        # Reports to
        reports_match = re.search(r"reports? to (?:the )?([^\n,\.]+)", text, re.IGNORECASE)
        if reports_match:
            context.reports_to = reports_match.group(1).strip()

        # Direct reports
        direct_match = re.search(r"(?:manag|lead|supervis).+?(\d+)\s*(?:direct reports?|people|engineers?|developers?)", text, re.IGNORECASE)
        if direct_match:
            context.direct_reports = int(direct_match.group(1))

        # Collaboration model
        if any(kw in text.lower() for kw in ["agile", "scrum", "sprint", "kanban"]):
            context.collaboration_model = "agile"
        elif "waterfall" in text.lower():
            context.collaboration_model = "waterfall"

        return context

    def _extract_culture_signals(self, text: str) -> CultureSignals:
        """Extract cultural signals."""
        signals = CultureSignals()
        text_lower = text.lower()

        # Values
        value_keywords = ["ownership", "transparency", "innovation", "collaboration", "excellence", "integrity",
                          "customer.obsess", "bias.for.action", "learn", "grow", "impact", "quality"]
        for kw in value_keywords:
            if kw in text_lower:
                signals.values.append(kw.replace(".", " "))

        # Work style
        style_keywords = ["remote", "hybrid", "async", "flexible", "fast.paced", "autonomous", "self.directed"]
        for kw in style_keywords:
            if kw in text_lower:
                signals.work_style.append(kw.replace(".", " "))

        # Red flags
        red_flag_keywords = ["wear many hats", "rockstar", "ninja", "guru", "fast.paced environment",
                             "work hard play hard", "unlimited vacation", "we're a family"]
        for kw in red_flag_keywords:
            if kw in text_lower:
                signals.red_flags.append(kw)

        return signals

    def _categorize_keywords(self, requirements: List[JobRequirement], text: str) -> tuple[List[str], List[str], List[str]]:
        """Categorize keywords by priority."""
        must_have = []
        should_have = []
        nice_to_have = []

        for req in requirements:
            kw = req.canonical_form
            if req.priority == RequirementPriority.MUST_HAVE:
                must_have.append(kw)
            elif req.priority == RequirementPriority.SHOULD_HAVE:
                should_have.append(kw)
            else:
                nice_to_have.append(kw)

        # Also extract from frequent terms in text
        text_lower = text.lower()
        freq_terms = {}
        for canonical in HARD_SKILL_INDEX:
            variants = canonical_variants({"hard": list(HARD_SKILL_INDEX.keys())}, canonical)
            total = sum(count_phrase(text_lower, v) for v in variants)
            if total >= 3:
                freq_terms[canonical] = total

        # Add frequent terms not already categorized
        for term, count in sorted(freq_terms.items(), key=lambda x: -x[1]):
            if term not in must_have and term not in should_have and term not in nice_to_have:
                if count >= 5:
                    must_have.append(term)
                elif count >= 3:
                    should_have.append(term)
                else:
                    nice_to_have.append(term)

        return must_have[:20], should_have[:15], nice_to_have[:10]

    def _extract_tech_stack(self, text: str, requirements: List[JobRequirement]) -> tuple[List[str], List[str]]:
        """Extract core and peripheral tech stack."""
        core = []
        peripheral = []

        # From requirements
        for req in requirements:
            if req.category == "hard_skill" and req.priority == RequirementPriority.MUST_HAVE:
                core.append(req.canonical_form)
            elif req.category == "hard_skill":
                peripheral.append(req.canonical_form)

        # From frequent mentions
        text_lower = text.lower()
        for canonical in HARD_SKILL_INDEX:
            if canonical in core or canonical in peripheral:
                continue
            variants = canonical_variants({"hard": list(HARD_SKILL_INDEX.keys())}, canonical)
            total = sum(count_phrase(text_lower, v) for v in variants)
            if total >= 4:
                core.append(canonical)
            elif total >= 2:
                peripheral.append(canonical)

        return core[:15], peripheral[:15]

    def _calculate_confidence(self, responsibilities, requirements, success_criteria, team_context, culture_signals) -> float:
        """Calculate overall analysis confidence."""
        score = 0.0
        if responsibilities:
            score += 0.25
        if requirements:
            score += 0.30
        if success_criteria:
            score += 0.15
        if team_context.team_size or team_context.reports_to:
            score += 0.15
        if culture_signals.values or culture_signals.work_style:
            score += 0.15
        return min(score, 1.0)


def analyze_job_requirements(job_text: str, job_metadata: Optional[Dict[str, Any]] = None) -> JobAnalysis:
    """Convenience function for job analysis."""
    analyzer = JobRequirementAnalyzer()
    return analyzer.analyze(job_text, job_metadata)