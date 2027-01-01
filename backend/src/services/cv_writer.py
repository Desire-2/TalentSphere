"""Profession-Specific CV Writer

Generates CV content using the content strategy, evidence profile, and job analysis.
Each profession family has tailored writing patterns and structures.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set
from copy import deepcopy
import json
import re

from src.services.candidate_evidence import CandidateEvidenceProfile, EvidenceCategory, EvidenceStatus
from src.services.job_requirements import JobAnalysis, JobRequirement, JobResponsibility
from src.services.content_strategy import (
    ContentStrategy,
    ProfessionFamily,
    SeniorityTier,
    WritingStrategy,
    SectionStrategy,
    ProfessionalPositioning,
)
from src.services.career_agent.nvidia_client import NvidiaClient
from src.services.career_agent.schemas import validate_document_content, SchemaValidationError


# ──────────────────────────────────────────────────────────────────────────────
# Banned phrases and preferred verbs (shared with prompt builder)
# ──────────────────────────────────────────────────────────────────────────────

BANNED_HARD = [
    "spearheaded", "leveraged", "orchestrated", "synergy", "synergies",
    "results-driven", "dynamic professional", "passionate about", "detail-oriented",
    "proven track record", "thought leader", "cutting-edge", "seamlessly",
    "transformative", "scalable solutions", "innovative solutions",
    "fast-paced environment", "exceeded expectations", "impactful",
    "actionable insights", "move the needle", "deep dive", "circle back",
    "bandwidth", "deliverables", "cross-functional teams to deliver",
    "wore many hats", "hit the ground running", "go-to person",
    "best-in-class", "robust", "best practices", "pain points",
]

BANNED_SOFT = [
    "collaborated", "partnered with", "drove", "championed", "pioneered",
    "streamlined", "optimized", "oversaw", "facilitated", "executed",
]

PREFERRED_VERBS = [
    "built", "wrote", "shipped", "fixed", "reduced", "grew", "cut",
    "launched", "redesigned", "negotiated", "hired", "trained", "presented",
    "analyzed", "proposed", "secured", "managed", "converted", "tested",
    "deployed", "authored", "migrated", "automated", "documented",
]


def _banned_phrase_block() -> str:
    hard = ", ".join(BANNED_HARD)
    soft = ", ".join(BANNED_SOFT)
    verbs = ", ".join(PREFERRED_VERBS)
    return f"""
LANGUAGE RULES (apply before writing a single word):

NEVER USE — these will be detected as AI-written:
{hard}

USE AT MOST ONCE PER DOCUMENT (then find an alternative):
{soft}

PREFERRED ACTION VERBS — concrete and specific:
{verbs}

WRITING PATTERN TESTS — before finalising any bullet, ask:
1. Could this sentence describe someone who works in a completely different industry? If yes, rewrite with specifics.
2. Does this bullet start with the same verb structure as the one above it? If yes, vary it.
3. Is there a number here? If not, is the qualitative impact still specific enough to be credible?
4. Would a recruiter reading this think "I've seen this exact phrasing on 100 CVs"? If yes, rewrite.
"""


# ──────────────────────────────────────────────────────────────────────────────
# Profession-Specific Prompt Builders
# ──────────────────────────────────────────────────────────────────────────────

class ProfessionPromptBuilder:
    """Base class for profession-specific prompt building."""

    def __init__(self, strategy: ContentStrategy, evidence: CandidateEvidenceProfile, job: Optional[JobAnalysis]):
        self.strategy = strategy
        self.evidence = evidence
        self.job = job
        self.positioning = strategy.professional_positioning
        self.writing = strategy.writing_strategy

    def get_verified_evidence(self, category) -> List:
        return self.evidence.get_verified_evidence(category)

    def get_inferred_evidence(self, category) -> List:
        return self.evidence.get_inferred_evidence(category)

    def build_full_prompt(self) -> str:
        """Build the complete generation prompt."""
        sections = []

        sections.append(self._build_header())
        sections.append(_banned_phrase_block())
        sections.append(self._build_candidate_data())
        sections.append(self._build_job_context())
        sections.append(self._build_positioning_guidance())
        sections.append(self._build_section_requirements())
        sections.append(self._build_writing_rules())
        sections.append(self._build_output_format())
        sections.append(self._build_hard_constraints())

        return "\n\n".join(sections)

    def _build_header(self) -> str:
        return f"""You are an expert CV writer specializing in {self.strategy.professional_positioning.one_liner}.
Your task is to write a CV that reads as if the candidate wrote it themselves — carefully, specifically, and without any corporate filler.

TARGET PROFESSION: {self.strategy.professional_positioning.one_liner}
SENIORITY: {self.strategy.writing_strategy.seniority_tier.value}
WRITING TONE: {self.strategy.writing_strategy.tone}
VERB STYLE: {self.strategy.writing_strategy.verb_style}
"""

    def _build_candidate_data(self) -> str:
        lines = ["──────────────────────────────────────────────────────────────────",
                 "CANDIDATE EVIDENCE (VERIFIED — DO NOT FABRICATE)",
                 "──────────────────────────────────────────────────────────────────"]

        # Identity
        identity = self.evidence.identity
        lines.append(f"Name: {identity.get('name', 'Candidate')}")
        lines.append(f"Email: {identity.get('email', '')}")
        lines.append(f"Phone: {identity.get('phone', '')}")
        lines.append(f"Location: {identity.get('location', '')}")
        lines.append(f"LinkedIn: {identity.get('linkedin_url', '')}")
        lines.append(f"GitHub: {identity.get('github_url', '')}")
        lines.append(f"Portfolio: {identity.get('portfolio_url', '')}")

        # Professional identity
        prof = self.evidence.professional_identity
        lines.append(f"\nProfessional Title: {prof.get('professional_title', 'Not specified')}")
        lines.append(f"Desired Position: {prof.get('desired_position', 'Open to opportunities')}")
        lines.append(f"Years of Experience: {prof.get('years_of_experience', 0)}")
        lines.append(f"Career Level: {prof.get('career_level', 'Not specified')}")

        # Work experience (all verified)
        exp_evidence = self.get_verified_evidence(EvidenceCategory.EMPLOYMENT)
        if exp_evidence:
            lines.append("\nWORK EXPERIENCE (ALL VERIFIED — INCLUDE EVERY ROLE):")
            for i, exp in enumerate(exp_evidence):
                p = exp.payload
                lines.append(f"\n  Role {i+1}: {p.get('title', 'Unknown')} at {p.get('company', 'Unknown')}")
                lines.append(f"    Location: {p.get('location', '')}")
                lines.append(f"    Dates: {p.get('start_date', '')} - {p.get('end_date', '') or 'Present'}")
                lines.append(f"    Description: {p.get('description', 'Not provided')}")
                if p.get('achievements'):
                    lines.append(f"    Achievements: {'; '.join(p['achievements'])}")
                if p.get('technologies'):
                    lines.append(f"    Technologies: {', '.join(p['technologies'])}")

        # Skills
        skill_evidence = self.get_verified_evidence(EvidenceCategory.SKILL)
        technical = [e.payload.get('skill') for e in skill_evidence if e.payload.get('type') == 'technical']
        soft = [e.payload.get('skill') for e in skill_evidence if e.payload.get('type') == 'soft']
        if technical:
            lines.append(f"\nTECHNICAL SKILLS (VERIFIED): {', '.join(technical)}")
        if soft:
            lines.append(f"SOFT SKILLS (VERIFIED): {', '.join(soft)}")

        # Education
        edu_evidence = self.get_verified_evidence(EvidenceCategory.EDUCATION)
        if edu_evidence:
            lines.append("\nEDUCATION (VERIFIED):")
            for edu in edu_evidence:
                p = edu.payload
                lines.append(f"  {p.get('degree', '')} in {p.get('field_of_study', '')} from {p.get('institution', '')}")
                if p.get('graduation_date'):
                    lines.append(f"    Graduation: {p['graduation_date']}")
                if p.get('honors'):
                    lines.append(f"    Honors: {p['honors']}")

        # Certifications
        cert_evidence = self.get_verified_evidence(EvidenceCategory.CERTIFICATION)
        if cert_evidence:
            lines.append("\nCERTIFICATIONS (VERIFIED):")
            for cert in cert_evidence:
                p = cert.payload
                lines.append(f"  {p.get('name', '')} from {p.get('issuer', '')} ({p.get('date_obtained', 'date unknown')})")

        # Projects
        proj_evidence = self.get_verified_evidence(EvidenceCategory.PROJECT)
        if proj_evidence:
            lines.append("\nPROJECTS (VERIFIED):")
            for proj in proj_evidence:
                p = proj.payload
                lines.append(f"  {p.get('name', '')}: {p.get('description', '')}")
                if p.get('technologies'):
                    lines.append(f"    Technologies: {', '.join(p['technologies'])}")
                if p.get('outcomes'):
                    lines.append(f"    Outcomes: {p['outcomes']}")

        return "\n".join(lines)

    def _build_job_context(self) -> str:
        if not self.job:
            return """──────────────────────────────────────────────────────────────────
NO SPECIFIC JOB TARGET — GENERAL PURPOSE CV
──────────────────────────────────────────────────────────────────

Optimise for broad ATS compatibility across the candidate's industry.
Strongest achievements and clearest career narrative.
Target position: {desired_position}.
Industry-standard terminology without over-indexing on any one role type.""".format(
                desired_position=self.evidence.professional_identity.get('desired_position', 'Not specified')
            )

        job = self.job
        lines = [
            "──────────────────────────────────────────────────────────────────",
            "TARGET JOB ANALYSIS",
            "──────────────────────────────────────────────────────────────────",
            f"Title: {job.title}",
            f"Company: {job.company}",
            f"Location: {job.location}",
            f"Level: {job.seniority_level.value}",
            f"Type: {job.employment_type}",
            f"\nJOB DESCRIPTION:\n{job.raw_text[:2000]}",
        ]

        if job.requirements:
            req_text = "\n".join([f"  - [{r.priority.value}] {r.text} ({r.category})" for r in job.requirements[:20]])
            lines.append(f"\nREQUIREMENTS:\n{req_text}")

        if job.responsibilities:
            resp_text = "\n".join([f"  - [{r.priority.value}] {r.text}" for r in job.responsibilities[:10]])
            lines.append(f"\nKEY RESPONSIBILITIES:\n{resp_text}")

        if job.must_have_keywords:
            lines.append(f"\nMUST-HAVE KEYWORDS: {', '.join(job.must_have_keywords[:15])}")
        if job.should_have_keywords:
            lines.append(f"SHOULD-HAVE KEYWORDS: {', '.join(job.should_have_keywords[:10])}")
        if job.core_tech_stack:
            lines.append(f"CORE TECH STACK: {', '.join(job.core_tech_stack[:15])}")

        if job.success_criteria:
            lines.append("\nSUCCESS CRITERIA:")
            for sc in job.success_criteria:
                lines.append(f"  - {sc.metric}: {sc.target} ({sc.timeframe})")

        return "\n".join(lines)

    def _build_positioning_guidance(self) -> str:
        return f"""──────────────────────────────────────────────────────────────────
PROFESSIONAL POSITIONING (THE NORTH STAR FOR ALL WRITING)
──────────────────────────────────────────────────────────────────

ONE-LINER: {self.positioning.one_liner}
NARRATIVE ANGLE: {self.positioning.narrative_angle}
UNIQUE SIGNALS: {'; '.join(self.positioning.unique_signals) if self.positioning.unique_signals else 'None identified'}
TARGET ALIGNMENT: {self.positioning.target_role_alignment if self.positioning.target_role_alignment else 'General positioning'}

Every section of this CV must reinforce this positioning. If a detail doesn't support it, condense or omit.
"""

    def _build_section_requirements(self) -> str:
        lines = ["──────────────────────────────────────────────────────────────────",
                 "SECTIONS TO GENERATE (IN PRIORITY ORDER)",
                 "──────────────────────────────────────────────────────────────────"]

        for section in self.strategy.section_strategies:
            lines.append(f"\n{section.section_name.upper()} — Priority {section.priority} — Depth: {section.depth}")
            if section.focus_areas:
                lines.append(f"  Focus: {', '.join(section.focus_areas)}")
            if section.target_bullet_count:
                lines.append(f"  Target bullets per role: {section.target_bullet_count}")
            if section.special_instructions:
                lines.append(f"  Instructions: {section.special_instructions}")

        return "\n".join(lines)

    def _build_writing_rules(self) -> str:
        lines = ["──────────────────────────────────────────────────────────────────",
                 "WRITING RULES — PROFESSION-SPECIFIC",
                 "──────────────────────────────────────────────────────────────────"]

        # Profession-specific rules
        profession_rules = self._get_profession_rules()
        for rule in profession_rules:
            lines.append(rule)

        # Universal rules
        lines.extend([
            "\nUNIVERSAL RULES:",
            "1. NO FABRICATION — Only use verified evidence. If evidence is missing, write qualitatively or omit.",
            "2. EVIDENCE CITATION — Every claim must be traceable to an evidence_id from the CANDIDATE EVIDENCE section.",
            "3. VARY OPENINGS — Mix verb openers, context openers, and result openers. No two consecutive bullets with same structure.",
            "4. VARY LENGTH — Mix punchy (<10 words) and detailed (20-30 words) bullets.",
            "5. METRICS ONLY WHERE EVIDENCED — A bullet with no number is better than a fabricated one.",
            "6. AT LEAST ONE TOOL/TECH PER ROLE — Name specific technologies.",
            "7. AT LEAST ONE COLLABORATION PER ROLE — Show cross-team work without using 'collaborated with cross-functional teams'.",
            "8. NO COMPANY NAMES IN SUMMARY — Keep summary universal.",
            "9. KEYWORD INTEGRATION — Use job terminology naturally. Max 2 repetitions per phrase.",
            "10. BANNED PHRASES — See list above. These will cause rejection.",
        ])

        return "\n".join(lines)

    def _get_profession_rules(self) -> List[str]:
        """Profession-specific writing rules."""
        profession = self.strategy.professional_positioning.one_liner.lower()

        if "software" in profession or "engineer" in profession or "developer" in profession:
            return [
                "SOFTWARE ENGINEERING SPECIFIC:",
                "- Lead with technical depth: name the exact stack, scale, and architectural decisions.",
                "- Quantify where possible: latency reduction, throughput increase, cost savings, bug reduction.",
                "- Show architectural thinking: microservices, event-driven, caching, database design.",
                "- Include at least one bullet per role about: testing, CI/CD, code review, or documentation.",
                "- For senior roles: emphasize technical leadership, mentoring, and architectural ownership.",
            ]

        if "data" in profession or "machine learning" in profession or "ai" in profession:
            return [
                "DATA SCIENCE / AI SPECIFIC:",
                "- Lead with problem type: classification, regression, NLP, CV, recommendation, forecasting.",
                "- Name the full pipeline: data collection → feature engineering → training → deployment → monitoring.",
                "- Quantify model impact: AUC improvement, latency reduction, business metric lift.",
                "- Mention scale: data volume, training time, inference latency, serving architecture.",
                "- Include at least one bullet on: experimentation, A/B testing, or model validation.",
            ]

        if "product" in profession:
            return [
                "PRODUCT MANAGEMENT SPECIFIC:",
                "- Lead with product outcomes: user growth, revenue, retention, engagement, NPS.",
                "- Show full lifecycle: discovery → prioritization → delivery → iteration.",
                "- Quantify: MAU/DAU growth, conversion rate improvement, revenue impact, time-to-market reduction.",
                "- Emphasize stakeholder management: engineering, design, sales, marketing, leadership.",
                "- Include at least one bullet on: prioritization framework, user research, or data-driven decisions.",
            ]

        if "executive" in profession or "director" in profession or "vp" in profession:
            return [
                "EXECUTIVE LEADERSHIP SPECIFIC:",
                "- Lead with business outcomes: revenue growth, cost reduction, team scaling, market expansion.",
                "- Show P&L ownership, org design, strategic planning, board/investor communication.",
                "- Quantify: team size managed, budget owned, revenue influenced, retention improved.",
                "- Emphasize: technical strategy, hiring/retention, culture building, cross-functional alignment.",
                "- Use board-level language. Strategy over tactics. Outcomes over activities.",
            ]

        if "project" in profession:
            return [
                "PROJECT MANAGEMENT SPECIFIC:",
                "- Lead with delivery outcomes: on-time %, budget adherence, scope management, stakeholder satisfaction.",
                "- Show methodology expertise: Agile/Scrum, Waterfall, hybrid, SAFe, Kanban.",
                "- Quantify: project count, budget size, team size, timeline, risk mitigation.",
                "- Emphasize: cross-functional coordination, vendor management, change management.",
                "- Include at least one bullet on: process improvement or tooling.",
            ]

        if "design" in profession or "ux" in profession:
            return [
                "DESIGN / UX SPECIFIC:",
                "- Lead with user outcomes: conversion improvement, task success rate, NPS, accessibility compliance.",
                "- Show process: research → ideation → prototyping → testing → handoff → iteration.",
                "- Name tools: Figma, Sketch, design systems, usability testing, analytics.",
                "- Quantify: design system adoption, component library coverage, handoff efficiency.",
                "- Include at least one bullet on: design systems, design ops, or cross-functional partnership.",
            ]

        return []

    def _build_output_format(self) -> str:
        return """──────────────────────────────────────────────────────────────────
OUTPUT FORMAT
──────────────────────────────────────────────────────────────────

Return ONLY valid JSON. No markdown, no code blocks, no preamble.

{
  "generation_notes": {
    "narrative_angle": "One sentence: the angle taken",
    "key_decisions": [
      "e.g., Ordered roles by relevance to target job, not date",
      "e.g., Used no metrics in customer support role because no data was available"
    ],
    "match_level": "HIGH | MEDIUM | LOW",
    "match_score": 0
  },
  "contact_information": {
    "full_name": "",
    "email": "",
    "phone": "",
    "location": "",
    "linkedin": "",
    "github": "",
    "portfolio": ""
  },
  "professional_summary": "",
  "professional_experience": [
    {
      "company": "",
      "position": "",
      "location": "",
      "start_date": "",
      "end_date": "",
      "achievements": []
    }
  ],
  "education": [
    {
      "institution": "",
      "degree": "",
      "field": "",
      "graduation_date": "",
      "gpa": "",
      "honors": "",
      "relevant_coursework": []
    }
  ],
  "technical_skills": {
    "programming_languages": [],
    "frameworks_tools": [],
    "databases": [],
    "cloud_devops": [],
    "methodologies": []
  },
  "core_competencies": [],
  "certifications": [
    {
      "name": "",
      "issuer": "",
      "date": "",
      "credential_id": ""
    }
  ],
  "projects": [
    {
      "title": "",
      "description": "",
      "technologies": [],
      "url": "",
      "impact": ""
    }
  ],
  "awards": [
    {
      "title": "",
      "issuer": "",
      "date": "",
      "description": ""
    }
  ],
  "references": [
    {
      "name": "",
      "position": "",
      "company": "",
      "email": "",
      "phone": "",
      "relationship": ""
    }
  ]
}

HARD CONSTRAINTS:
1. NO fabrication — only use data provided above.
2. Include ALL work experiences provided. None may be omitted.
3. Skills must be evidenced by work history or projects.
4. No company or organisation names in professional_summary.
5. Valid JSON only — no trailing commas, proper string escaping.
6. Generate only the sections listed in SECTIONS TO GENERATE.
"""

    def _build_hard_constraints(self) -> str:
        return """
──────────────────────────────────────────────────────────────────
FINAL REMINDERS
──────────────────────────────────────────────────────────────────

- The recruiter reads this in 6 seconds. Make every word earn its place.
- If you cannot verify a metric from the evidence, write the qualitative truth instead.
- Banned phrases are not suggestions — they are hard constraints.
- Your output will be parsed as JSON. Invalid JSON = failed generation.
- The candidate will read this and ask "Did I really write this?" It must pass that test.

Generate the CV now.
"""


# ──────────────────────────────────────────────────────────────────────────────
# Specialized Prompt Builders for Each Profession Family
# ──────────────────────────────────────────────────────────────────────────────

class SoftwareEngineeringPromptBuilder(ProfessionPromptBuilder):
    """Specialized for software engineering roles."""

    def _get_profession_rules(self) -> List[str]:
        return [
            "SOFTWARE ENGINEERING SPECIFIC:",
            "- Lead with technical depth: name the exact stack, scale, and architectural decisions.",
            "- Quantify where possible: latency reduction, throughput increase, cost savings, bug reduction.",
            "- Show architectural thinking: microservices, event-driven, caching, database design, API design.",
            "- Include at least one bullet per role about: testing (unit/integration/e2e), CI/CD, code review, documentation, or observability.",
            "- For senior roles: emphasize technical leadership, mentoring, architectural ownership, and cross-team initiatives.",
            "- Mention specific databases, message queues, caching layers, cloud services, and infrastructure as code.",
            "- Distinguish between: backend, frontend, fullstack, mobile, embedded, systems, platform, tooling.",
            "- If fullstack: show depth on both sides, not just 'React + Node'.",
        ]


class DataSciencePromptBuilder(ProfessionPromptBuilder):
    """Specialized for data science / ML / AI roles."""

    def _get_profession_rules(self) -> List[str]:
        return [
            "DATA SCIENCE / AI SPECIFIC:",
            "- Lead with problem type: classification, regression, NLP, computer vision, recommendation, forecasting, anomaly detection.",
            "- Name the full pipeline: data collection → cleaning → feature engineering → training → validation → deployment → monitoring.",
            "- Quantify model impact: AUC/accuracy/F1 improvement, latency reduction, business metric lift (revenue, retention, conversion).",
            "- Mention scale: training data volume, feature count, training time, inference latency, serving architecture (batch/real-time).",
            "- Include at least one bullet on: experimentation (A/B testing), model validation, drift detection, or feature store.",
            "- Mention specific frameworks: TensorFlow, PyTorch, scikit-learn, XGBoost, LightGBM, Hugging Face, LangChain.",
            "- Distinguish: ML engineering (productionizing), research (novel architectures), applied ML (business problems).",
            "- For MLE roles: emphasize CI/CD for ML, feature stores, model registries, monitoring, automated retraining.",
        ]


class ProductManagementPromptBuilder(ProfessionPromptBuilder):
    """Specialized for product management roles."""

    def _get_profession_rules(self) -> List[str]:
        return [
            "PRODUCT MANAGEMENT SPECIFIC:",
            "- Lead with product outcomes: user growth (MAU/DAU), revenue, retention, engagement, NPS, conversion rate.",
            "- Show full lifecycle: discovery (user research, data analysis) → prioritization (RICE, WSJF) → delivery → iteration.",
            "- Quantify: MAU/DAU growth %, revenue impact $, retention improvement %, time-to-market reduction.",
            "- Emphasize stakeholder management: engineering, design, sales, marketing, support, leadership, external partners.",
            "- Include at least one bullet on: prioritization framework, user research methodology, data-driven decision making.",
            "- Mention methodologies: Agile/Scrum, Shape Up, dual-track, OKRs, North Star metric, jobs-to-be-done.",
            "- Distinguish: B2B vs B2C, platform vs consumer, early-stage vs growth vs mature products.",
            "- Show technical depth appropriate to role: API design, data modeling, architecture discussions.",
        ]


class ExecutiveLeadershipPromptBuilder(ProfessionPromptBuilder):
    """Specialized for executive / VP / Director / CTO roles."""

    def _get_profession_rules(self) -> List[str]:
        return [
            "EXECUTIVE LEADERSHIP SPECIFIC:",
            "- Lead with business outcomes: revenue growth %, cost reduction $, team scaling (headcount), market expansion.",
            "- Show P&L ownership, org design, strategic planning, board/investor communication, M&A integration.",
            "- Quantify: team size managed (direct + indirect), budget owned ($), revenue influenced ($), retention improved (%).",
            "- Emphasize: technical strategy (build vs buy, cloud migration, platformization), hiring/retention, culture building.",
            "- Use board-level language. Strategy over tactics. Outcomes over activities. Vision over tasks.",
            "- Mention: hiring plans, performance management, compensation philosophy, DEI initiatives, succession planning.",
            "- Show cross-functional alignment: product, engineering, sales, marketing, finance, operations.",
            "- Distinguish: CTO (technical vision), VP Engineering (execution), Director (team leadership), Engineering Manager (delivery).",
        ]


class ProjectManagementPromptBuilder(ProfessionPromptBuilder):
    """Specialized for project / program management roles."""

    def _get_profession_rules(self) -> List[str]:
        return [
            "PROJECT / PROGRAM MANAGEMENT SPECIFIC:",
            "- Lead with delivery outcomes: on-time delivery %, budget adherence %, scope management, stakeholder satisfaction.",
            "- Show methodology expertise: Agile/Scrum (SAFe, LeSS), Waterfall, hybrid, Kanban, SAFe, Prince2, PMP.",
            "- Quantify: project count, budget size ($), team size, timeline, risk mitigation count, change requests managed.",
            "- Emphasize: cross-functional coordination, vendor management, change management, resource planning, dependency mapping.",
            "- Include at least one bullet on: process improvement, tooling (Jira, MS Project, Asana, Monday), reporting/dashboarding.",
            "- Mention: risk registers, RAID logs, RACI matrices, critical path, earned value, resource leveling.",
            "- Distinguish: Program Manager (multi-project), Project Manager (single project), PMO, Scrum Master, Delivery Lead.",
            "- For Technical PM: show technical depth — architecture discussions, API design, data flows, trade-off decisions.",
        ]


class DesignUXPromptBuilder(ProfessionPromptBuilder):
    """Specialized for design / UX / UI roles."""

    def _get_profession_rules(self) -> List[str]:
        return [
            "DESIGN / UX SPECIFIC:",
            "- Lead with user outcomes: conversion improvement %, task success rate %, NPS, accessibility compliance (WCAG).",
            "- Show process: research (interviews, surveys, analytics) → ideation → prototyping → usability testing → handoff → iteration.",
            "- Name tools: Figma, Sketch, Adobe XD, Framer, Principle, Zeplin, Storybook, design tokens, design systems.",
            "- Quantify: design system adoption %, component library coverage, handoff efficiency (dev time saved), usability metrics.",
            "- Include at least one bullet on: design systems, design ops, cross-functional partnership (eng, PM, marketing).",
            "- Mention: user research methods, journey mapping, service design, interaction design, visual design, motion design.",
            "- Show portfolio thinking: case studies with problem → process → solution → impact.",
            "- Distinguish: Product Designer (end-to-end), UX Researcher, UI Designer, Design Systems, Design Ops, Content Designer.",
        ]


class GeneralPromptBuilder(ProfessionPromptBuilder):
    """Fallback for general/unspecialized roles."""

    def _get_profession_rules(self) -> List[str]:
        return [
            "GENERAL PROFESSIONAL SPECIFIC:",
            "- Lead with your strongest, most relevant achievements for the target role.",
            "- Quantify wherever your evidence supports it. Qualitative specifics where it doesn't.",
            "- Show progression: increasing scope, responsibility, complexity, or impact over time.",
            "- Emphasize transferable skills that match the job requirements.",
            "- Use the job's terminology naturally. Don't force keywords.",
            "- Every role should show at least one specific tool, system, or methodology you used.",
            "- Show collaboration without using the phrase 'collaborated with cross-functional teams'.",
        ]


# ──────────────────────────────────────────────────────────────────────────────
# CV Writer Orchestrator
# ──────────────────────────────────────────────────────────────────────────────

PROFESSION_BUILDERS = {
    ProfessionFamily.SOFTWARE_ENGINEERING: SoftwareEngineeringPromptBuilder,
    ProfessionFamily.DATA_SCIENCE_AI: DataSciencePromptBuilder,
    ProfessionFamily.DEVOPS_CLOUD: SoftwareEngineeringPromptBuilder,  # Similar patterns
    ProfessionFamily.PRODUCT_MANAGEMENT: ProductManagementPromptBuilder,
    ProfessionFamily.PROJECT_MANAGEMENT: ProjectManagementPromptBuilder,
    ProfessionFamily.DESIGN_UX: DesignUXPromptBuilder,
    ProfessionFamily.MARKETING_GROWTH: GeneralPromptBuilder,
    ProfessionFamily.SALES_BD: GeneralPromptBuilder,
    ProfessionFamily.FINANCE_ACCOUNTING: GeneralPromptBuilder,
    ProfessionFamily.HR_TALENT: GeneralPromptBuilder,
    ProfessionFamily.OPERATIONS: GeneralPromptBuilder,
    ProfessionFamily.EXECUTIVE_LEADERSHIP: ExecutiveLeadershipPromptBuilder,
    ProfessionFamily.ACADEMIC_RESEARCH: GeneralPromptBuilder,
    ProfessionFamily.HEALTHCARE: GeneralPromptBuilder,
    ProfessionFamily.EDUCATION: GeneralPromptBuilder,
    ProfessionFamily.GENERAL: GeneralPromptBuilder,
}


class CVWriter:
    """Orchestrates CV generation using profession-specific prompt builders."""

    def __init__(self, ai_client: Optional[NvidiaClient] = None):
        self.ai_client = ai_client or NvidiaClient()

    def generate(
        self,
        strategy: ContentStrategy,
        evidence: CandidateEvidenceProfile,
        job: Optional[JobAnalysis] = None,
    ) -> Dict[str, Any]:
        """Generate CV content using the strategy."""

        # Select the appropriate prompt builder
        builder_class = PROFESSION_BUILDERS.get(
            strategy.professional_positioning.one_liner.split()[0].lower() if strategy.professional_positioning.one_liner else "general",
            GeneralPromptBuilder
        )
        # Better: use profession family from strategy
        builder_class = PROFESSION_BUILDERS.get(
            ProfessionFamily.__members__.get(strategy.professional_positioning.one_liner.split()[0].upper().replace(" ", "_"), ProfessionFamily.GENERAL),
            GeneralPromptBuilder
        )
        # Actually, the strategy doesn't store profession_family directly, infer from positioning
        builder_class = self._select_builder(strategy)

        builder = builder_class(strategy, evidence, job)
        prompt = builder.build_full_prompt()

        # Generate with AI
        response = self.ai_client.complete_structured(
            prompt,
            temperature=0.1,
            max_tokens=8192,
        )

        # Parse and validate
        cv_data = self._parse_response(response.data)

        # Post-process: humanize, sanitize
        cv_data = self._post_process(cv_data, strategy, evidence, job)

        return cv_data

    def _select_builder(self, strategy: ContentStrategy) -> type:
        """Select builder based on strategy positioning."""
        one_liner = strategy.professional_positioning.one_liner.lower()

        if any(kw in one_liner for kw in ["software", "engineer", "developer", "sde", "swe"]):
            return SoftwareEngineeringPromptBuilder
        if any(kw in one_liner for kw in ["data", "machine learning", "ml", "ai engineer", "data scientist"]):
            return DataSciencePromptBuilder
        if any(kw in one_liner for kw in ["product manager", "pm "]):
            return ProductManagementPromptBuilder
        if any(kw in one_liner for kw in ["executive", "director", "vp ", "cto", "chief", "head of"]):
            return ExecutiveLeadershipPromptBuilder
        if any(kw in one_liner for kw in ["project manager", "program manager", "scrum master"]):
            return ProjectManagementPromptBuilder
        if any(kw in one_liner for kw in ["designer", "ux", "ui", "design"]):
            return DesignUXPromptBuilder

        return GeneralPromptBuilder

    def _parse_response(self, response_data: Any) -> Dict[str, Any]:
        """Parse AI response into CV data."""
        if isinstance(response_data, dict):
            return response_data

        if isinstance(response_data, str):
            # Try to extract JSON
            try:
                return json.loads(response_data)
            except json.JSONDecodeError:
                # Try to extract from markdown
                import re
                match = re.search(r'```json\s*(.*?)\s*```', response_data, re.DOTALL)
                if match:
                    return json.loads(match.group(1))
                match = re.search(r'\{.*\}', response_data, re.DOTALL)
                if match:
                    return json.loads(match.group(0))

        # Fallback
        return self._get_default_structure()

    def _get_default_structure(self) -> Dict[str, Any]:
        return {
            "contact_information": {},
            "professional_summary": "",
            "professional_experience": [],
            "education": [],
            "technical_skills": {},
            "core_competencies": [],
            "certifications": [],
            "projects": [],
            "awards": [],
            "references": [],
        }

    def _post_process(
        self,
        cv_data: Dict[str, Any],
        strategy: ContentStrategy,
        evidence: CandidateEvidenceProfile,
        job: Optional[JobAnalysis],
    ) -> Dict[str, Any]:
        """Post-process generated CV."""

        # Sanitize summary (remove company names)
        if cv_data.get("professional_summary"):
            cv_data["professional_summary"] = self._sanitize_summary(cv_data["professional_summary"], job)

        # Ensure all experiences are included
        exp_evidence = evidence.get_verified_evidence(EvidenceCategory.EMPLOYMENT)
        if len(cv_data.get("professional_experience", [])) < len(exp_evidence):
            # Add missing experiences from evidence
            self._ensure_all_experiences(cv_data, exp_evidence)

        # Add references from evidence
        cv_data["references"] = self._extract_references(evidence)

        # Add generation metadata
        cv_data["generation_metadata"] = {
            "strategy_version": "2.0",
            "profession_family": strategy.professional_positioning.one_liner,
            "template_key": strategy.template_key,
            "evidence_count": len(evidence.evidence_sources),
            "prioritized_evidence": strategy.prioritized_evidence_ids,
        }

        return cv_data

    def _sanitize_summary(self, summary: str, job: Optional[JobAnalysis]) -> str:
        """Remove company names from summary."""
        if not summary:
            return summary

        cleaned = summary
        if job and job.company:
            # Remove "at Company", "for Company", "with Company"
            company = job.company
            cleaned = re.sub(rf"\b(at|for|with)\s+{re.escape(company)}\b", "", cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(rf"\b{re.escape(company)}'s\b", "", cleaned, flags=re.IGNORECASE)

        # Normalize whitespace
        cleaned = re.sub(r"\s{2,}", " ", cleaned)
        cleaned = re.sub(r"\s+([,.;:])", r"\1", cleaned)
        cleaned = cleaned.strip(" ,;:")

        return cleaned

    def _ensure_all_experiences(self, cv_data: Dict, exp_evidence: List) -> None:
        """Ensure all verified experiences appear in CV."""
        existing_companies = set()
        for exp in cv_data.get("professional_experience", []):
            existing_companies.add(exp.get("company", "").lower())

        for evidence in exp_evidence:
            company = evidence.payload.get("company", "").lower()
            if company and company not in existing_companies:
                # Add missing experience
                cv_data["professional_experience"].append({
                    "company": evidence.payload.get("company", ""),
                    "position": evidence.payload.get("title", ""),
                    "location": evidence.payload.get("location", ""),
                    "start_date": evidence.payload.get("start_date", ""),
                    "end_date": evidence.payload.get("end_date", ""),
                    "achievements": evidence.payload.get("achievements", []) or ["Contributed to team objectives"],
                })

    def _extract_references(self, evidence: CandidateEvidenceProfile) -> List[Dict]:
        """Extract references from evidence."""
        refs = []
        for e in evidence.get_verified_evidence(EvidenceCategory.REFERENCE):
            p = e.payload
            refs.append({
                "name": p.get("name", ""),
                "position": p.get("position", ""),
                "company": p.get("company", ""),
                "email": p.get("email", ""),
                "phone": p.get("phone", ""),
                "relationship": p.get("relationship", ""),
            })
        return refs


def generate_cv(
    strategy: ContentStrategy,
    evidence: CandidateEvidenceProfile,
    job: Optional[JobAnalysis] = None,
    ai_client: Optional[NvidiaClient] = None,
) -> Dict[str, Any]:
    """Convenience function to generate a CV."""
    writer = CVWriter(ai_client)
    return writer.generate(strategy, evidence, job)