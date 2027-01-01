"""Professional Document Design System

Seven distinct design families with professional typography, layout, and rendering.
Each family has its own design philosophy, not just CSS variations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from enum import Enum

from src.services.content_strategy import ProfessionFamily, SeniorityTier


class DesignFamily(str, Enum):
    """Seven professional design families."""
    EXECUTIVE_PROFESSIONAL = "executive_professional"
    MODERN_CORPORATE = "modern_corporate"
    TECHNICAL_PROFESSIONAL = "technical_professional"
    ACADEMIC_RESEARCH = "academic_research"
    GRADUATE_ENTRY = "graduate_entry"
    CREATIVE_PROFESSIONAL = "creative_professional"
    MINIMALIST_ATS = "minimalist_ats"


@dataclass
class TypographySpec:
    """Complete typography specification for a design."""
    # Font stacks (web-safe + fallbacks)
    heading_font: str
    body_font: str
    mono_font: str

    # Font sizes (pt)
    name_size: float
    headline_size: float
    section_title_size: float
    entry_title_size: float
    body_size: float
    meta_size: float
    contact_size: float

    # Line heights
    heading_line_height: float
    body_line_height: float

    # Letter spacing
    name_tracking: str  # e.g., "-0.4pt", "0.16em"
    section_tracking: str

    # Font weights
    name_weight: int
    section_weight: int
    body_weight: int
    bold_weight: int


@dataclass
class SpacingSpec:
    """Complete spacing system."""
    # Margins (pt)
    page_margin_top: float
    page_margin_bottom: float
    page_margin_left: float
    page_margin_right: float

    # Section spacing
    section_gap: float
    section_title_gap: float  # After section title
    entry_gap: float
    bullet_gap: float

    # Paragraph spacing
    paragraph_gap: float

    # Header/footer
    header_height: float
    footer_height: float

    # Base unit (pt)
    base_unit: float = 4.0  # Base unit in pt (4pt = ~1.4mm)


@dataclass
class ColorSpec:
    """Color specification."""
    # Primary colors
    primary_ink: str          # Main text color
    secondary_ink: str        # Secondary text
    muted_ink: str            # Muted/meta text

    # Accent
    accent_color: str         # Design family accent
    accent_light: str         # Light variant for backgrounds
    accent_dark: str          # Dark variant for text on accent

    # Rules/borders
    rule_color: str           # Section rules, borders
    rule_light: str           # Light borders

    # Backgrounds
    page_background: str
    section_background: str   # For tinted sections

    # Links
    link_color: str
    link_hover: str

    # Grayscale mode
    grayscale: bool = False


@dataclass
class LayoutSpec:
    """Layout behavior."""
    # Column structure
    single_column: bool = True
    max_content_width: float = 180.0  # mm

    # Header style
    header_style: str = "standard"  # "standard", "tinted_block", "left_bar", "double_rule", "accent_bar"
    header_padding: float = 8.0

    # Section title style
    section_title_style: str = "underline"  # "underline", "left_bar", "tinted_bg", "double_underline", "uppercase_tracked"
    section_title_case: str = "title"  # "title", "uppercase", "sentence"

    # Entry layout
    entry_layout: str = "standard"  # "standard", "left_meta", "inline_meta"
    date_alignment: str = "right"  # "right", "left", "inline"

    # Bullet style
    bullet_style: str = "disc"  # "disc", "dash", "arrow", "square"

    # Visual details
    name_transform: str = "none"  # "none", "uppercase", "small_caps"
    role_style: str = "italic"  # "italic", "bold", "small_caps", "accent_color"
    contact_style: str = "standard"  # "standard", "small_caps", "mono"


@dataclass
class DesignSpec:
    """Complete design specification for a template family."""
    family: DesignFamily
    label: str
    description: str
    best_for: List[str]

    typography: TypographySpec
    spacing: SpacingSpec
    color: ColorSpec
    layout: LayoutSpec

    # Font embedding hints for PDF
    embed_fonts: List[str] = field(default_factory=list)

    # ATS compatibility
    ats_safe: bool = True
    tables_allowed: bool = False
    images_allowed: bool = False


# ──────────────────────────────────────────────────────────────────────────────
# Design Family Specifications
# ──────────────────────────────────────────────────────────────────────────────

DESIGN_FAMILIES: Dict[DesignFamily, DesignSpec] = {

    DesignFamily.EXECUTIVE_PROFESSIONAL: DesignSpec(
        family=DesignFamily.EXECUTIVE_PROFESSIONAL,
        label="Executive Professional",
        description="Sophisticated serif with navy palette, refined double rule, and small-caps contact line for senior roles.",
        best_for=["C-Suite", "VP", "Director", "Senior Management", "Board Candidates"],

        typography=TypographySpec(
            heading_font="Georgia, 'Times New Roman', Times, serif",
            body_font="Georgia, 'Times New Roman', Times, serif",
            mono_font="'Courier New', Courier, monospace",
            name_size=22.0,
            headline_size=12.0,
            section_title_size=10.5,
            entry_title_size=10.5,
            body_size=10.0,
            meta_size=8.7,
            contact_size=8.5,
            heading_line_height=1.2,
            body_line_height=1.45,
            name_tracking="-0.2pt",
            section_tracking="0.9pt",
            name_weight=700,
            section_weight=700,
            body_weight=400,
            bold_weight=700,
        ),

        spacing=SpacingSpec(
            page_margin_top=14.0,
            page_margin_bottom=14.0,
            page_margin_left=16.0,
            page_margin_right=16.0,
            section_gap=10.0,
            section_title_gap=5.0,
            entry_gap=7.0,
            bullet_gap=1.5,
            paragraph_gap=3.0,
            header_height=28.0,
            footer_height=8.0,
        ),

        color=ColorSpec(
            primary_ink="#14213D",
            secondary_ink="#2D3748",
            muted_ink="#4A5568",
            accent_color="#1E3A5F",
            accent_light="#E8F0FA",
            accent_dark="#14213D",
            rule_color="#B7C3D4",
            rule_light="#E8EFF7",
            page_background="#FFFFFF",
            section_background="#F8FAFC",
            link_color="#1E3A5F",
            link_hover="#14213D",
            grayscale=False,
        ),

        layout=LayoutSpec(
            header_style="double_rule",
            section_title_style="underline",
            section_title_case="uppercase",
            entry_layout="standard",
            date_alignment="right",
            bullet_style="disc",
            name_transform="none",
            role_style="italic",
            contact_style="small_caps",
        ),

        embed_fonts=["Georgia"],
        ats_safe=True,
    ),

    DesignFamily.MODERN_CORPORATE: DesignSpec(
        family=DesignFamily.MODERN_CORPORATE,
        label="Modern Corporate",
        description="Clean sans-serif with an accent rule and colored section headings. The default all-purpose professional design.",
        best_for=["Corporate", "Business", "Finance", "Consulting", "General Professional"],

        typography=TypographySpec(
            heading_font="Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif",
            body_font="Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif",
            mono_font="'JetBrains Mono', 'Courier New', Courier, monospace",
            name_size=22.0,
            headline_size=10.5,
            section_title_size=10.5,
            entry_title_size=10.0,
            body_size=10.0,
            meta_size=8.7,
            contact_size=8.5,
            heading_line_height=1.25,
            body_line_height=1.42,
            name_tracking="-0.4pt",
            section_tracking="0.7pt",
            name_weight=700,
            section_weight=700,
            body_weight=400,
            bold_weight=600,
        ),

        spacing=SpacingSpec(
            page_margin_top=12.0,
            page_margin_bottom=14.0,
            page_margin_left=14.0,
            page_margin_right=14.0,
            section_gap=10.0,
            section_title_gap=5.0,
            entry_gap=7.0,
            bullet_gap=1.5,
            paragraph_gap=3.0,
            header_height=24.0,
            footer_height=8.0,
        ),

        color=ColorSpec(
            primary_ink="#102A43",
            secondary_ink="#33404F",
            muted_ink="#5D6B7E",
            accent_color="#0F766E",
            accent_light="#E7F6F2",
            accent_dark="#0B5D52",
            rule_color="#D8E1E7",
            rule_light="#EFF4F5",
            page_background="#FFFFFF",
            section_background="#F7F5F2",
            link_color="#0F766E",
            link_hover="#0B5D52",
            grayscale=False,
        ),

        layout=LayoutSpec(
            header_style="accent_rule",
            section_title_style="underline",
            section_title_case="uppercase",
            entry_layout="standard",
            date_alignment="right",
            bullet_style="disc",
            name_transform="none",
            role_style="accent_color",
            contact_style="standard",
        ),

        embed_fonts=["Inter"],
        ats_safe=True,
    ),

    DesignFamily.TECHNICAL_PROFESSIONAL: DesignSpec(
        family=DesignFamily.TECHNICAL_PROFESSIONAL,
        label="Technical Professional",
        description="Monospace accents for dates and skills with left-bar section headings for engineering profiles.",
        best_for=["Software Engineers", "Data Scientists", "DevOps", "IT Specialists", "Engineering"],

        typography=TypographySpec(
            heading_font="Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif",
            body_font="Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif",
            mono_font="'JetBrains Mono', 'Fira Code', 'Courier New', Courier, monospace",
            name_size=21.0,
            headline_size=10.0,
            section_title_size=10.0,
            entry_title_size=10.0,
            body_size=10.0,
            meta_size=8.4,
            contact_size=8.5,
            heading_line_height=1.3,
            body_line_height=1.45,
            name_tracking="-0.3pt",
            section_tracking="0.6pt",
            name_weight=700,
            section_weight=700,
            body_weight=400,
            bold_weight=600,
        ),

        spacing=SpacingSpec(
            page_margin_top=12.0,
            page_margin_bottom=14.0,
            page_margin_left=14.0,
            page_margin_right=14.0,
            section_gap=10.0,
            section_title_gap=5.0,
            entry_gap=7.0,
            bullet_gap=1.5,
            paragraph_gap=3.0,
            header_height=22.0,
            footer_height=8.0,
        ),

        color=ColorSpec(
            primary_ink="#0F172A",
            secondary_ink="#334155",
            muted_ink="#475569",
            accent_color="#2563A6",
            accent_light="#EFF6FF",
            accent_dark="#1E40AF",
            rule_color="#E2E8F0",
            rule_light="#F1F5F9",
            page_background="#FFFFFF",
            section_background="#F8FAFC",
            link_color="#2563A6",
            link_hover="#1E40AF",
            grayscale=False,
        ),

        layout=LayoutSpec(
            header_style="left_bar",
            section_title_style="left_bar",
            section_title_case="uppercase",
            entry_layout="left_meta",
            date_alignment="left",
            bullet_style="dash",
            name_transform="none",
            role_style="mono",
            contact_style="mono",
        ),

        embed_fonts=["Inter", "JetBrains Mono"],
        ats_safe=True,
    ),

    DesignFamily.ACADEMIC_RESEARCH: DesignSpec(
        family=DesignFamily.ACADEMIC_RESEARCH,
        label="Academic Research",
        description="Serif with burgundy rules and italic roles for publications, teaching, and research CVs.",
        best_for=["Researchers", "Academics", "PhD Candidates", "Postdocs", "Professors"],

        typography=TypographySpec(
            heading_font="Cambria, Georgia, 'Times New Roman', Times, serif",
            body_font="Cambria, Georgia, 'Times New Roman', Times, serif",
            mono_font="'Courier New', Courier, monospace",
            name_size=20.0,
            headline_size=11.0,
            section_title_size=10.5,
            entry_title_size=10.0,
            body_size=10.0,
            meta_size=8.5,
            contact_size=8.5,
            heading_line_height=1.25,
            body_line_height=1.5,
            name_tracking="-0.2pt",
            section_tracking="0.8pt",
            name_weight=600,
            section_weight=600,
            body_weight=400,
            bold_weight=600,
        ),

        spacing=SpacingSpec(
            page_margin_top=16.0,
            page_margin_bottom=16.0,
            page_margin_left=18.0,
            page_margin_right=18.0,
            section_gap=12.0,
            section_title_gap=6.0,
            entry_gap=8.0,
            bullet_gap=2.0,
            paragraph_gap=4.0,
            header_height=30.0,
            footer_height=10.0,
        ),

        color=ColorSpec(
            primary_ink="#3B1D26",
            secondary_ink="#4A3038",
            muted_ink="#555555",
            accent_color="#8A3346",
            accent_light="#FDF2F4",
            accent_dark="#3B1D26",
            rule_color="#D9C2C9",
            rule_light="#F5EEEF",
            page_background="#FFFFFF",
            section_background="#FAF8F9",
            link_color="#8A3346",
            link_hover="#5C2330",
            grayscale=False,
        ),

        layout=LayoutSpec(
            header_style="standard",
            section_title_style="underline",
            section_title_case="title",
            entry_layout="standard",
            date_alignment="right",
            bullet_style="disc",
            name_transform="none",
            role_style="italic",
            contact_style="standard",
        ),

        embed_fonts=["Cambria"],
        ats_safe=True,
    ),

    DesignFamily.GRADUATE_ENTRY: DesignSpec(
        family=DesignFamily.GRADUATE_ENTRY,
        label="Graduate / Entry-Level",
        description="Friendly accent headings on pale tint bands — ideal when education and projects lead the story.",
        best_for=["Students", "Recent Graduates", "Early Career", "Internships", "Career Changers"],

        typography=TypographySpec(
            heading_font="Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif",
            body_font="Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif",
            mono_font="'JetBrains Mono', 'Courier New', Courier, monospace",
            name_size=20.0,
            headline_size=10.5,
            section_title_size=10.0,
            entry_title_size=10.0,
            body_size=10.0,
            meta_size=8.5,
            contact_size=8.5,
            heading_line_height=1.3,
            body_line_height=1.5,
            name_tracking="-0.2pt",
            section_tracking="0.5pt",
            name_weight=700,
            section_weight=700,
            body_weight=400,
            bold_weight=600,
        ),

        spacing=SpacingSpec(
            page_margin_top=14.0,
            page_margin_bottom=14.0,
            page_margin_left=16.0,
            page_margin_right=16.0,
            section_gap=10.0,
            section_title_gap=4.0,
            entry_gap=6.0,
            bullet_gap=1.5,
            paragraph_gap=3.0,
            header_height=26.0,
            footer_height=8.0,
        ),

        color=ColorSpec(
            primary_ink="#16213A",
            secondary_ink="#2D3B4E",
            muted_ink="#5B6B7C",
            accent_color="#2563A6",
            accent_light="#F2F6FA",
            accent_dark="#1D4ED8",
            rule_color="#CBD5E1",
            rule_light="#EFF4FA",
            page_background="#FFFFFF",
            section_background="#F8FAFC",
            link_color="#2563A6",
            link_hover="#1D4ED8",
            grayscale=False,
        ),

        layout=LayoutSpec(
            header_style="tinted_block",
            section_title_style="tinted_bg",
            section_title_case="title",
            entry_layout="standard",
            date_alignment="right",
            bullet_style="disc",
            name_transform="none",
            role_style="accent_color",
            contact_style="standard",
        ),

        embed_fonts=["Inter"],
        ats_safe=True,
    ),

    DesignFamily.CREATIVE_PROFESSIONAL: DesignSpec(
        family=DesignFamily.CREATIVE_PROFESSIONAL,
        label="Creative Professional",
        description="Tinted header block with a bold accent bar — personality that still exports as selectable text.",
        best_for=["Designers", "Marketing", "Creative Roles", "Content", "Media"],

        typography=TypographySpec(
            heading_font="Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif",
            body_font="Inter, 'Helvetica Neue', Helvetica, Arial, sans-serif",
            mono_font="'JetBrains Mono', 'Courier New', Courier, monospace",
            name_size=22.0,
            headline_size=10.5,
            section_title_size=10.5,
            entry_title_size=10.0,
            body_size=10.0,
            meta_size=8.5,
            contact_size=8.5,
            heading_line_height=1.25,
            body_line_height=1.45,
            name_tracking="-0.4pt",
            section_tracking="0.5pt",
            name_weight=700,
            section_weight=700,
            body_weight=400,
            bold_weight=600,
        ),

        spacing=SpacingSpec(
            page_margin_top=12.0,
            page_margin_bottom=14.0,
            page_margin_left=14.0,
            page_margin_right=14.0,
            section_gap=10.0,
            section_title_gap=5.0,
            entry_gap=7.0,
            bullet_gap=1.5,
            paragraph_gap=3.0,
            header_height=28.0,
            footer_height=8.0,
        ),

        color=ColorSpec(
            primary_ink="#0F2E2B",
            secondary_ink="#1A3D38",
            muted_ink="#4A5A55",
            accent_color="#0F766E",
            accent_light="#F7FBFA",
            accent_dark="#0B4D44",
            rule_color="#C4E0DA",
            rule_light="#E8F5F2",
            page_background="#FFFFFF",
            section_background="#F7FBFA",
            link_color="#0F766E",
            link_hover="#0B4D44",
            grayscale=False,
        ),

        layout=LayoutSpec(
            header_style="accent_bar",
            section_title_style="underline",
            section_title_case="uppercase",
            entry_layout="standard",
            date_alignment="right",
            bullet_style="disc",
            name_transform="none",
            role_style="bold",
            contact_style="standard",
        ),

        embed_fonts=["Inter"],
        ats_safe=True,
    ),

    DesignFamily.MINIMALIST_ATS: DesignSpec(
        family=DesignFamily.MINIMALIST_ATS,
        label="Minimalist ATS",
        description="Grayscale airy layout with wide-tracked uppercase name and hairline rules. No color at all. Maximum parse safety.",
        best_for=["Strict ATS", "Government", "Conservative Corporations", "High-Volume Applications"],

        typography=TypographySpec(
            heading_font="'Helvetica Neue', Helvetica, Arial, sans-serif",
            body_font="'Helvetica Neue', Helvetica, Arial, sans-serif",
            mono_font="'Courier New', Courier, monospace",
            name_size=17.0,
            headline_size=10.0,
            section_title_size=10.0,
            entry_title_size=10.0,
            body_size=10.0,
            meta_size=8.5,
            contact_size=8.5,
            heading_line_height=1.3,
            body_line_height=1.45,
            name_tracking="0.16em",
            section_tracking="0.14em",
            name_weight=400,
            section_weight=500,
            body_weight=400,
            bold_weight=500,
        ),

        spacing=SpacingSpec(
            page_margin_top=14.0,
            page_margin_bottom=14.0,
            page_margin_left=16.0,
            page_margin_right=16.0,
            section_gap=12.0,
            section_title_gap=6.0,
            entry_gap=8.0,
            bullet_gap=2.0,
            paragraph_gap=4.0,
            header_height=22.0,
            footer_height=8.0,
        ),

        color=ColorSpec(
            primary_ink="#111111",
            secondary_ink="#333333",
            muted_ink="#555555",
            accent_color="#1A1A1A",
            accent_light="#FFFFFF",
            accent_dark="#111111",
            rule_color="#CCCCCC",
            rule_light="#E6E6E6",
            page_background="#FFFFFF",
            section_background="#FFFFFF",
            link_color="#111111",
            link_hover="#333333",
            grayscale=True,
        ),

        layout=LayoutSpec(
            header_style="hairline",
            section_title_style="underline",
            section_title_case="uppercase",
            entry_layout="standard",
            date_alignment="right",
            bullet_style="disc",
            name_transform="uppercase",
            role_style="bold",
            contact_style="standard",
        ),

        embed_fonts=["Helvetica"],
        ats_safe=True,
    ),
}


# ──────────────────────────────────────────────────────────────────────────────
# Design Selector
# ──────────────────────────────────────────────────────────────────────────────

def select_design_family(
    profession: str,
    seniority: str,
    preferences: Optional[Dict] = None,
) -> DesignFamily:
    """Select the best design family for a candidate."""

    # User preference override
    if preferences and preferences.get("design_family"):
        try:
            return DesignFamily(preferences["design_family"])
        except ValueError:
            pass

    prof_lower = profession.lower()
    seniority_lower = seniority.lower()

    # Graduate / Entry - check FIRST before profession keywords
    if seniority_lower in ("entry", "junior", "student", "graduate", "intern"):
        return DesignFamily.GRADUATE_ENTRY

    # Executive
    if any(kw in prof_lower for kw in ["executive", "director", "vp ", "vice president", "chief", "cto", "ceo", "head of"]):
        return DesignFamily.EXECUTIVE_PROFESSIONAL

    # Technical
    if any(kw in prof_lower for kw in ["software", "engineer", "developer", "data", "ml", "ai", "devops", "cloud", "platform", "backend", "frontend", "fullstack", "sre"]):
        return DesignFamily.TECHNICAL_PROFESSIONAL

    # Academic
    if any(kw in prof_lower for kw in ["research", "academic", "phd", "professor", "postdoc", "scientist", "scholar"]):
        return DesignFamily.ACADEMIC_RESEARCH

    # Creative
    if any(kw in prof_lower for kw in ["design", "ux", "ui", "creative", "marketing", "content", "brand", "media"]):
        return DesignFamily.CREATIVE_PROFESSIONAL

    # Senior leadership
    if seniority_lower in ("lead", "executive", "director"):
        return DesignFamily.EXECUTIVE_PROFESSIONAL

    # Default modern corporate
    return DesignFamily.MODERN_CORPORATE


def get_design_spec(family: DesignFamily) -> DesignSpec:
    """Get the complete design specification for a family."""
    return DESIGN_FAMILIES.get(family, DESIGN_FAMILIES[DesignFamily.MODERN_CORPORATE])


def get_design_family_payload() -> List[Dict]:
    """Public catalog for frontend template picker."""
    payload = []
    for family, spec in DESIGN_FAMILIES.items():
        payload.append({
            "key": family.value,
            "label": spec.label,
            "description": spec.description,
            "best_for": spec.best_for,
            "grayscale": spec.color.grayscale,
            "accent_color": spec.color.accent_color,
            "preview": {
                "heading_font": spec.typography.heading_font,
                "body_font": spec.typography.body_font,
                "accent_color": spec.color.accent_color,
            },
        })
    return payload