"""Central configuration for the TalentSphere Resume Intelligence Engine."""

from __future__ import annotations

RI_ENGINE_VERSION = "ts-rie-1.0"

RI_DISCLAIMER = (
    "TalentSphere Resume Match Score is an independent estimate calculated only from the resume "
    "and job description you provided. It is not an employer ATS score, is not affiliated with any "
    "applicant tracking system, and does not guarantee interviews or employment outcomes."
)

# Default transparent weights (must sum to 100).
RI_DEFAULT_WEIGHTS = {
    "hard_skills": 35,
    "experience": 20,
    "title": 15,
    "education": 10,
    "soft_skills": 10,
    "other_keywords": 10,
}

RI_WEIGHT_MIN = 0
RI_WEIGHT_MAX = 100

# Free-tier monthly allowances. Active paid subscribers are unlimited.
RI_FREE_LIMITS = {
    "match_report": 10,
    "optimization_ai": 5,
    "cover_letter": 3,
}

# NVIDIA model routing — primary default with explicit fallbacks.
# The NvidiaClient (ai.py) will attempt these models in order; if the primary
# is unavailable or returns an error, it falls through to the next model in the
# list.  All other models not listed here are handled by the client's existing
# default model logic.
RI_NVIDIA_MODELS = (
    # Decision model — used for structured approval/review prompts
    # (e.g. "safe_to_run" checks).  Transport: NVIDIA /v1/systemone endpoint.
    {
        "key": "decision",
        "model": "nvidia/nemotron-3.5-decision-8b",
        "endpoint": "https://integrate.api.nvidia.com/v1/systemone",
        "description": "Nemotron 3.5 Decision 8B for deterministic yes/no decisions.",
    },
    # Chat / completion model — the main NVIDIA text generation path used by
    # the Resume Intelligence AI enrichment (cover letters, optimization
    # suggestions, guidance, etc.).  Transport: NVIDIA /v1/chat/completions.
    {
        "key": "chat",
        "model": "qwen/qwen4-35b-a3b",
        "endpoint": "https://integrate.api.nvidia.com/v1/chat/completions",
        "description": "Qwen4 35B A3B as the primary NVIDIA chat completion model.",
    },
)

# Builder templates are ATS-friendly single-column designs mapped onto the
# existing Career Studio template registry so PDF/DOCX rendering stays in one
# place.
RI_BUILDER_TEMPLATES = (
    {
        "key": "traditional",
        "label": "Traditional",
        "template_key": "ats_safe",
        "description": "Plain, conservative layout with standard headings — safest for strict parsers.",
        "grayscale": True,
    },
    {
        "key": "modern",
        "label": "Modern",
        "template_key": "modern_professional",
        "description": "Clean single-column layout with a subtle accent and clear hierarchy.",
        "grayscale": False,
    },
    {
        "key": "entry-level",
        "label": "Entry-Level",
        "template_key": "graduate",
        "description": "Education-forward layout for students and early-career candidates.",
        "grayscale": False,
    },
    {
        "key": "experienced",
        "label": "Experienced",
        "template_key": "executive",
        "description": "Leadership-forward layout emphasising scope and impact.",
        "grayscale": False,
    },
    {
        "key": "technical",
        "label": "Technical",
        "template_key": "technical",
        "description": "Skills-forward layout for engineering and specialist roles.",
        "grayscale": False,
    },
)

RI_DEFAULT_TEMPLATE_KEY = "ats_safe"

RI_SECTION_TYPES = (
    "summary",
    "experience",
    "education",
    "technical_skills",
    "soft_skills",
    "skills",
    "projects",
    "certifications",
    "memberships",
    "languages",
    "volunteer",
    "publications",
    "awards",
    "additional",
    "custom",
)

RI_SECTION_DEFAULT_TITLES = {
    "summary": "Professional Summary",
    "experience": "Work Experience",
    "education": "Education",
    "technical_skills": "Technical Skills",
    "soft_skills": "Soft Skills",
    "skills": "Skills",
    "projects": "Projects",
    "certifications": "Certifications",
    "memberships": "Professional Memberships",
    "languages": "Languages",
    "volunteer": "Volunteer Experience",
    "publications": "Publications",
    "awards": "Awards",
    "additional": "Additional Information",
    "custom": "New Section",
}

RI_ALLOWED_UPLOAD_EXTENSIONS = (".pdf", ".docx", ".txt")

RI_MAX_UPLOAD_BYTES = 10 * 1024 * 1024

RI_MAX_JOB_URL_BYTES = 2 * 1024 * 1024

RI_COVER_LETTER_ACTIONS = (
    "rewrite",
    "tone",
    "shorter",
    "persuasive",
    "opening",
    "paragraph",
    "personalize",
    "professional",
)

RI_OPTIMIZATION_ACTIONS = (
    "improve",
    "rewrite",
    "shorten",
    "expand",
    "professionalize",
    "tailor",
    "restore",
)
