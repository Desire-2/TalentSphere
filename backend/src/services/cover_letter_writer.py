"""Professional Cover Letter Writer

Generates tailored cover letters that complement the CV, not duplicate it.
Uses the same evidence profile and job analysis for consistency.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import json
import re

from src.services.candidate_evidence import CandidateEvidenceProfile, EvidenceCategory
from src.services.job_requirements import JobAnalysis
from src.services.content_strategy import ContentStrategy
from src.services.career_agent.nvidia_client import NvidiaClient


# ──────────────────────────────────────────────────────────────────────────────
# Cover Letter Prompt Builder
# ──────────────────────────────────────────────────────────────────────────────

BANNED_COVER_LETTER_PHRASES = [
    "I am writing to apply",
    "I am writing to express my interest",
    "I believe I am the perfect candidate",
    "I would be a great fit",
    "I am confident that my skills",
    "I have a passion for",
    "I am a hard worker",
    "I am a quick learner",
    "I work well under pressure",
    "I am a team player",
    "I think outside the box",
    "I go above and beyond",
    "I wear many hats",
    "I hit the ground running",
    "I am detail-oriented",
    "I am results-driven",
]

PREFERRED_OPENINGS = [
    "Your work in [specific area] caught my attention because...",
    "Having spent [X] years [specific domain], I was drawn to...",
    "The challenge of [specific problem from job] aligns with my experience...",
    "As someone who has [specific achievement], I understand...",
    "When I saw [company]'s mission to [specific mission], it resonated because...",
]

COVER_LETTER_STRUCTURE = """
STRUCTURE (4-5 paragraphs, 250-400 words total):

PARAGRAPH 1 — THE HOOK (50-70 words)
- Specific connection to the company/role
- Not "I am writing to apply" — open with substance
- Reference something specific: their product, mission, recent news, technical challenge

PARAGRAPH 2 — THE EVIDENCE (80-120 words)
- 1-2 concrete achievements from CV that directly address job requirements
- Use the same language as the job posting
- Quantify where evidenced, qualitative specifics where not
- This is NOT a summary of the CV — it's the "why me" for THIS role

PARAGRAPH 3 — THE FIT (60-80 words)
- Cultural/values alignment (if genuine)
- Working style match (remote, async, collaborative, autonomous)
- Unique perspective you bring (career pivot, unusual skill combo, domain expertise)

PARAGRAPH 4 — THE CALL TO ACTION (30-50 words)
- Clear next step
- Professional closing
- Not desperate, not arrogant
"""


def build_cover_letter_prompt(
    strategy: ContentStrategy,
    evidence: CandidateEvidenceProfile,
    job: Optional[JobAnalysis],
    tone: str = "professional",
) -> str:
    """Build the cover letter generation prompt."""

    positioning = strategy.professional_positioning
    writing = strategy.writing_strategy

    # Gather key evidence for the letter
    exp_evidence = evidence.get_verified_evidence(EvidenceCategory.EMPLOYMENT)[:3]
    skill_evidence = evidence.get_verified_evidence(EvidenceCategory.SKILL)
    technical_skills = [e.payload.get("skill") for e in skill_evidence if e.payload.get("type") == "technical"][:8]

    # Job-specific keywords
    job_keywords = []
    if job:
        job_keywords = job.must_have_keywords[:8] + job.should_have_keywords[:5]

    # Key achievements to reference
    achievements = []
    for exp in exp_evidence:
        for ach in exp.payload.get("achievements", []):
            if any(char.isdigit() for char in ach):
                achievements.append(ach)
    achievements = achievements[:3]

    prompt = f"""You are an expert cover letter writer. Write a cover letter that complements the CV — it should NOT repeat the CV. It should explain WHY this candidate for THIS role.

TARGET ROLE: {job.title if job else 'General Application'}
TARGET COMPANY: {job.company if job else 'Target Company'}
CANDIDATE: {strategy.professional_positioning.one_liner}
CANDIDATE NARRATIVE: {strategy.professional_positioning.narrative_angle}
TONE: {tone}

BANNED OPENINGS (never use):
{', '.join(BANNED_COVER_LETTER_PHRASES)}

{COVER_LETTER_STRUCTURE}

CANDIDATE KEY ACHIEVEMENTS (use 1-2, only these exact phrases):
{chr(10).join(f'- {a}' for a in achievements) if achievements else '- No quantified achievements in evidence'}

CANDIDATE TOP SKILLS (reference naturally):
{', '.join(technical_skills)}

JOB REQUIREMENTS TO ADDRESS:
{chr(10).join(f'- {kw}' for kw in job_keywords[:8]) if job_keywords else '- General role'}

COMPANY CONTEXT:
{job.raw_text[:1000] if job else 'Not specified'}

WRITING RULES:
1. NO banned openings. Open with substance.
2. Every claim must be traceable to the candidate's actual achievements above.
3. Use the job's terminology naturally. Max 2 uses per keyword.
4. 250-400 words total. 4-5 paragraphs.
5. Professional but not stiff. Human voice.
6. No "I am writing to apply" or "I believe I am the perfect candidate".
7. If you reference a skill, it must be in the candidate's skill list above.
8. No fabrication. If evidence doesn't support a claim, don't make it.

OUTPUT FORMAT (JSON only):
{{
  "header": {{
    "name": "{evidence.identity.get('name', '')}",
    "professional_title": "{evidence.professional_identity.get('professional_title', '')}",
    "email": "{evidence.identity.get('email', '')}",
    "phone": "{evidence.identity.get('phone', '')}",
    "location": "{evidence.identity.get('location', '')}",
    "links": []
  }},
  "recipient": {{
    "company": "{job.company if job else ''}",
    "role": "{job.title if job else ''}",
    "address": "",
    "salutation": "Dear Hiring Manager,"
  }},
  "subject": "Application for {job.title if job else 'Position'} — {evidence.identity.get('name', '')}",
  "body": {{
    "paragraphs": [
      {{"text": "Paragraph 1 text...", "evidence_ids": ["ev_1", "ev_2"]}},
      {{"text": "Paragraph 2 text...", "evidence_ids": ["ev_3"]}},
      {{"text": "Paragraph 3 text...", "evidence_ids": ["ev_4"]}},
      {{"text": "Paragraph 4 text...", "evidence_ids": []}}
    ],
    "closing": "Sincerely,"
  }}
}}

Generate the cover letter now.
"""
    return prompt


class CoverLetterWriter:
    """Generates cover letters using the evidence profile and job analysis."""

    def __init__(self, ai_client: Optional[NvidiaClient] = None):
        self.ai_client = ai_client or NvidiaClient()

    def generate(
        self,
        strategy: ContentStrategy,
        evidence: CandidateEvidenceProfile,
        job: Optional[JobAnalysis] = None,
        tone: str = "professional",
    ) -> Dict[str, Any]:
        """Generate a cover letter."""
        prompt = build_cover_letter_prompt(strategy, evidence, job, tone)
        response = self.ai_client.complete_structured(prompt, max_tokens=4096)

        letter_data = self._parse_response(response.data)
        letter_data = self._post_process(letter_data, evidence, job)

        return letter_data

    def _parse_response(self, response_data: Any) -> Dict[str, Any]:
        if isinstance(response_data, dict):
            return response_data
        if isinstance(response_data, str):
            try:
                return json.loads(response_data)
            except json.JSONDecodeError:
                import re
                match = re.search(r'\{.*\}', response_data, re.DOTALL)
                if match:
                    return json.loads(match.group(0))
        return self._get_default_structure()

    def _get_default_structure(self) -> Dict[str, Any]:
        return {
            "header": {},
            "recipient": {},
            "subject": "",
            "body": {"paragraphs": [], "closing": "Sincerely,"},
        }

    def _post_process(self, letter_data: Dict, evidence: CandidateEvidenceProfile, job: Optional[JobAnalysis]) -> Dict:
        # Ensure header has candidate info
        if "header" not in letter_data:
            letter_data["header"] = {}

        letter_data["header"].setdefault("name", evidence.identity.get("name", ""))
        letter_data["header"].setdefault("professional_title", evidence.professional_identity.get("professional_title", ""))
        letter_data["header"].setdefault("email", evidence.identity.get("email", ""))
        letter_data["header"].setdefault("phone", evidence.identity.get("phone", ""))
        letter_data["header"].setdefault("location", evidence.identity.get("location", ""))
        letter_data["header"].setdefault("links", [
            l for l in [
                evidence.identity.get("linkedin_url"),
                evidence.identity.get("github_url"),
                evidence.identity.get("portfolio_url"),
            ] if l
        ])

        # Ensure recipient
        if "recipient" not in letter_data:
            letter_data["recipient"] = {}

        if job:
            letter_data["recipient"].setdefault("company", job.company)
            letter_data["recipient"].setdefault("role", job.title)

        letter_data["recipient"].setdefault("salutation", "Dear Hiring Manager,")

        # Ensure subject
        if "subject" not in letter_data:
            letter_data["subject"] = f"Application for {job.title if job else 'Position'} — {evidence.identity.get('name', '')}"

        # Validate paragraphs have evidence_ids
        if "body" in letter_data and "paragraphs" in letter_data["body"]:
            for para in letter_data["body"]["paragraphs"]:
                if "evidence_ids" not in para:
                    para["evidence_ids"] = []

        return letter_data


def generate_cover_letter(
    strategy: ContentStrategy,
    evidence: CandidateEvidenceProfile,
    job: Optional[JobAnalysis] = None,
    tone: str = "professional",
    ai_client: Optional[NvidiaClient] = None,
) -> Dict[str, Any]:
    """Convenience function to generate a cover letter."""
    writer = CoverLetterWriter(ai_client)
    return writer.generate(strategy, evidence, job, tone)