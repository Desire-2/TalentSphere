"""Enhanced Document Renderer with Pagination Engine and Visual Quality Assurance

Replaces the basic CareerDocumentRenderer with:
- Template-aware DOCX rendering
- Pagination engine with intelligent page breaks
- Visual quality assurance (overflow, orphan detection)
- Font embedding for PDF
- Consistent output across formats
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple
import re
import tempfile
import os

from src.services.document_design import (
    DesignFamily,
    DesignSpec,
    get_design_spec,
    select_design_family,
)

# Optional imports with graceful degradation
try:
    from weasyprint import HTML, CSS
    from weasyprint.text.fonts import FontConfiguration
    WEASYPRINT_AVAILABLE = True
except ImportError:
    WEASYPRINT_AVAILABLE = False

try:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.section import WD_ORIENT
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml.ns import qn, nsdecls
    from docx.oxml import parse_xml
    from docx.shared import Inches, Pt, Cm, RGBColor, Emu
    from docx.enum.text import WD_COLOR_INDEX
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

try:
    from pdf2image import convert_from_bytes
    from PIL import Image
    PDF2IMAGE_AVAILABLE = True
except ImportError:
    PDF2IMAGE_AVAILABLE = False

try:
    import pypdf
    PYPDF_AVAILABLE = True
except ImportError:
    PYPDF_AVAILABLE = False


class RenderError(RuntimeError):
    """Rendering error."""
    pass


@dataclass
class RenderedDocument:
    """Result of document rendering."""
    payload: bytes
    content_type: str
    filename: str
    page_count: Optional[int] = None
    quality_report: Optional[Dict[str, Any]] = None


@dataclass
class QualityIssue:
    """A quality issue detected during visual inspection."""
    type: str  # "overflow", "orphan", "widow", "margin", "spacing", "font", "blank_page"
    severity: str  # "error", "warning", "info"
    page: Optional[int]
    description: str
    suggestion: str


class PaginationEngine:
    """Intelligent pagination for document content."""

    def __init__(self, design: DesignSpec):
        self.design = design
        self.spacing = design.spacing
        self.typography = design.typography

        # Content height estimates (in points)
        self.estimates = {
            "header": design.spacing.header_height,
            "footer": design.spacing.footer_height,
            "section_title": design.typography.section_title_size * design.typography.heading_line_height + design.spacing.section_title_gap,
            "entry_title": design.typography.entry_title_size * 1.3 + 2,
            "entry_meta": design.typography.meta_size * 1.2 + 1,
            "body_line": design.typography.body_size * design.typography.body_line_height,
            "bullet": design.typography.body_size * 1.3,
            "paragraph": design.typography.body_size * design.typography.body_line_height + design.spacing.paragraph_gap,
        }

    def calculate_content_height(self, content: Dict[str, Any]) -> float:
        """Estimate total content height in points."""
        height = 0.0

        # Header
        height += self.estimates["header"]

        # Sections
        for section in content.get("sections", []):
            height += self.estimates["section_title"]

            for entry in section.get("entries", []):
                # Entry heading
                height += self.estimates["entry_title"]
                # Entry meta (dates, location)
                if entry.get("dates") or entry.get("location"):
                    height += self.estimates["entry_meta"]
                # Entry text
                if entry.get("text"):
                    lines = self._estimate_text_lines(entry["text"])
                    height += lines * self.estimates["body_line"]
                # Bullets
                for bullet in entry.get("bullets", []):
                    if bullet.get("text"):
                        height += self.estimates["bullet"]

            height += self.spacing.section_gap

        return height

    def _estimate_text_lines(self, text: str, max_chars_per_line: int = 90) -> int:
        """Estimate number of lines for a text block."""
        if not text:
            return 0
        # Rough estimate: avg chars per line
        total_chars = len(text)
        return max(1, (total_chars + max_chars_per_line - 1) // max_chars_per_line)

    def get_page_height(self) -> float:
        """Get available content height per page (A4)."""
        page_height_pt = 841.89  # A4 height in points (297mm)
        return page_height_pt - self.spacing.page_margin_top - self.spacing.page_margin_bottom

    def estimate_page_count(self, content: Dict[str, Any]) -> int:
        """Estimate number of pages needed."""
        content_height = self.calculate_content_height(content)
        page_height = self.get_page_height()
        return max(1, int((content_height + page_height - 1) // page_height) + 1)


class VisualQualityInspector:
    """Inspects rendered documents for visual quality issues."""

    def __init__(self, design: DesignSpec):
        self.design = design

    def inspect_pdf(self, pdf_bytes: bytes) -> Tuple[int, List[QualityIssue]]:
        """Inspect a PDF for quality issues."""
        issues = []
        page_count = 0

        if not PYPDF_AVAILABLE:
            return 0, [QualityIssue(
                type="font",
                severity="warning",
                page=None,
                description="pypdf not available for PDF inspection",
                suggestion="Install pypdf for automated quality checks"
            )]

        try:
            reader = pypdf.PdfReader(BytesIO(pdf_bytes))
            page_count = len(reader.pages)

            for i, page in enumerate(reader.pages):
                page_num = i + 1
                issues.extend(self._inspect_page(page, page_num))

        except Exception as e:
            issues.append(QualityIssue(
                type="font",
                severity="error",
                page=None,
                description=f"PDF inspection failed: {str(e)}",
                suggestion="Regenerate PDF"
            ))

        return page_count, issues

    def _inspect_page(self, page, page_num: int) -> List[QualityIssue]:
        """Inspect a single PDF page."""
        issues = []

        # Extract text and check for issues
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""

        # Check for blank page (very little text)
        if len(text.strip()) < 50:
            issues.append(QualityIssue(
                type="blank_page",
                severity="warning",
                page=page_num,
                description="Page appears nearly blank",
                suggestion="Check for content overflow or excessive margins"
            ))

        # Check for cut-off text (ends mid-sentence without punctuation)
        if text and not text.rstrip().endswith(('.', '!', '?', ':', ';')):
            last_chars = text[-100:] if len(text) > 100 else text
            if not re.search(r'[.!?]["\']?\s*$', last_chars):
                issues.append(QualityIssue(
                    type="overflow",
                    severity="warning",
                    page=page_num,
                    description="Page content may be cut off mid-sentence",
                    suggestion="Adjust content flow or enable widow/orphan protection"
                ))

        # Check for orphaned headers (section title at bottom with no content)
        lines = text.split('\n')
        for i, line in enumerate(lines):
            line = line.strip()
            if line and line.isupper() and len(line) < 50:
                # Potential section title
                if i == len(lines) - 1 or (i < len(lines) - 1 and not lines[i + 1].strip()):
                    issues.append(QualityIssue(
                        type="orphan",
                        severity="warning",
                        page=page_num,
                        description=f"Possible orphaned section title: '{line[:50]}'",
                        suggestion="Enable 'keep with next' for section headings"
                    ))

        return issues

    def inspect_docx(self, docx_bytes: bytes) -> List[QualityIssue]:
        """Inspect a DOCX for quality issues."""
        issues = []

        if not DOCX_AVAILABLE:
            return [QualityIssue(
                type="font",
                severity="warning",
                page=None,
                description="python-docx not available for DOCX inspection",
                suggestion="Install python-docx for automated quality checks"
            )]

        try:
            doc = Document(BytesIO(docx_bytes))

            # Check margins
            for section in doc.sections:
                margins = {
                    "top": section.top_margin,
                    "bottom": section.bottom_margin,
                    "left": section.left_margin,
                    "right": section.right_margin,
                }
                expected_top = Inches(self.design.spacing.page_margin_top / 72)
                if abs(section.top_margin - expected_top) > Inches(0.05):
                    issues.append(QualityIssue(
                        type="margin",
                        severity="info",
                        page=None,
                        description=f"Top margin {section.top_margin} differs from design spec {expected_top}",
                        suggestion="Verify template margins match design spec"
                    ))

            # Check for empty paragraphs at end
            paragraphs = list(doc.paragraphs)
            empty_at_end = 0
            for p in reversed(paragraphs):
                if not p.text.strip():
                    empty_at_end += 1
                else:
                    break
            if empty_at_end > 2:
                issues.append(QualityIssue(
                    type="spacing",
                    severity="info",
                    page=None,
                    description=f"{empty_at_end} empty paragraphs at document end",
                    suggestion="Remove trailing empty paragraphs"
                ))

        except Exception as e:
            issues.append(QualityIssue(
                type="font",
                severity="warning",
                page=None,
                description=f"DOCX inspection failed: {str(e)}",
                suggestion="Regenerate DOCX"
            ))

        return issues


class EnhancedDocumentRenderer:
    """Enhanced document renderer with quality assurance."""

    def __init__(self):
        self.font_config = FontConfiguration() if WEASYPRINT_AVAILABLE else None

    def render(
        self,
        document_type: str,
        content: Dict[str, Any],
        settings: Dict[str, Any],
        title: str,
        format: str,
        design_family: Optional[str] = None,
        profession: Optional[str] = None,
        seniority: Optional[str] = None,
        quality_check: bool = True,
        max_quality_retries: int = 2,
    ) -> RenderedDocument:
        """Render document with quality assurance."""

        # Select design family
        if design_family:
            try:
                family = DesignFamily(design_family)
            except ValueError:
                family = select_design_family(profession or "", seniority or "")
        else:
            family = select_design_family(profession or "", seniority or "")

        design = get_design_spec(family)
        settings = {**settings, "template_key": family.value, "design_family": family.value}

        # Generate document
        for attempt in range(max_quality_retries + 1):
            if format == "pdf":
                rendered = self._render_pdf(document_type, content, settings, title, design, family)
            elif format == "docx":
                rendered = self._render_docx(document_type, content, settings, title, design, family)
            elif format == "txt":
                rendered = self._render_txt(document_type, content, settings, title)
            else:
                raise RenderError(f"Unsupported format: {format}")

            # Quality check
            if quality_check:
                quality_report = self._quality_check(rendered, design, format)
                rendered.quality_report = quality_report

                # Check for critical issues
                critical_issues = [i for i in quality_report.get("issues", []) if i.get("severity") == "error"]
                if critical_issues and attempt < max_quality_retries:
                    # Try to fix and retry
                    content = self._attempt_fix(content, critical_issues, design)
                    continue

                break

        return rendered

    def _render_pdf(self, document_type: str, content: Dict, settings: Dict, title: str, design: DesignSpec, family: DesignFamily) -> RenderedDocument:
        """Render PDF with WeasyPrint."""
        if not WEASYPRINT_AVAILABLE:
            raise RenderError("WeasyPrint not available for PDF rendering")

        # Generate HTML
        html = self._generate_html(document_type, content, settings, design, family)

        # Create CSS with design spec
        css = self._generate_pdf_css(design)

        # Render
        try:
            font_config = FontConfiguration()
            html_doc = HTML(string=html)
            pdf_bytes = html_doc.write_pdf(
                stylesheets=[CSS(string=css, font_config=self.font_config)],
                font_config=font_config,
            )
        except Exception as e:
            raise RenderError(f"PDF generation failed: {str(e)}")

        # Count pages
        page_count = None
        if PYPDF_AVAILABLE:
            try:
                reader = pypdf.PdfReader(BytesIO(pdf_bytes))
                page_count = len(reader.pages)
            except Exception:
                pass

        base_name = re.sub(r"[^A-Za-z0-9._-]+", "-", (title or "document").strip()).strip("-.")[:100] or "document"
        return RenderedDocument(
            payload=pdf_bytes,
            content_type="application/pdf",
            filename=f"{base_name}.pdf",
            page_count=page_count,
        )

    def _render_docx(self, document_type: str, content: Dict, settings: Dict, title: str, design: DesignSpec, family: DesignFamily) -> RenderedDocument:
        """Render DOCX with template-aware styling."""
        if not DOCX_AVAILABLE:
            raise RenderError("python-docx not available for DOCX rendering")

        doc = Document()

        # Page setup
        section = doc.sections[0]
        section.page_width = Cm(21.0)
        section.page_height = Cm(29.7)
        section.top_margin = Cm(design.spacing.page_margin_top / 28.35)  # pt to cm
        section.bottom_margin = Cm(design.spacing.page_margin_bottom / 28.35)
        section.left_margin = Cm(design.spacing.page_margin_left / 28.35)
        section.right_margin = Cm(design.spacing.page_margin_right / 28.35)

        # Apply design-aware styles
        self._apply_docx_styles(doc, design)

        # Header
        header = content.get("header", {})
        self._add_docx_header(doc, header, design)

        # Content
        if document_type == "COVER_LETTER":
            self._fill_cover_docx(doc, content, design)
        else:
            self._fill_cv_docx(doc, content, design)

        # Save
        output = BytesIO()
        doc.save(output)

        base_name = re.sub(r"[^A-Za-z0-9._-]+", "-", (title or "document").strip()).strip("-.")[:100] or "document"
        return RenderedDocument(
            payload=output.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename=f"{base_name}.docx",
        )

    def _apply_docx_styles(self, doc: Document, design: DesignSpec) -> None:
        """Apply design-aware styles to DOCX."""
        typography = design.typography
        color = design.color

        # Normal style
        normal = doc.styles["Normal"]
        normal.font.name = typography.body_font.split(",")[0].strip().strip("'\"")
        normal.font.size = Pt(typography.body_size)
        normal.font.color.rgb = RGBColor.from_string(color.primary_ink.lstrip("#"))
        normal.paragraph_format.line_spacing = Pt(typography.body_size * typography.body_line_height)
        normal.paragraph_format.space_after = Pt(design.spacing.paragraph_gap)
        normal.paragraph_format.space_before = Pt(0)

        # Heading styles
        for level in range(1, 4):
            style_name = f"Heading {level}"
            if style_name in doc.styles:
                style = doc.styles[style_name]
                style.font.name = typography.heading_font.split(",")[0].strip().strip("'\"")
                style.font.color.rgb = RGBColor.from_string(color.accent_color.lstrip("#"))
                if level == 1:
                    style.font.size = Pt(typography.name_size)
                elif level == 2:
                    style.font.size = Pt(typography.section_title_size)
                else:
                    style.font.size = Pt(typography.entry_title_size)

        # List bullet style
        if "List Bullet" in doc.styles:
            bullet_style = doc.styles["List Bullet"]
            bullet_style.font.name = typography.body_font.split(",")[0].strip().strip("'\"")
            bullet_style.font.size = Pt(typography.body_size)
            bullet_style.font.color.rgb = RGBColor.from_string(color.primary_ink.lstrip("#"))

    def _add_docx_header(self, doc: Document, header: Dict, design: DesignSpec) -> None:
        """Add header with design-aware formatting."""
        typography = design.typography
        color = design.color

        # Name
        name_para = doc.add_paragraph()
        name_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = name_para.add_run(header.get("name", ""))
        run.bold = True
        run.font.size = Pt(typography.name_size)
        run.font.color.rgb = RGBColor.from_string(color.primary_ink.lstrip("#"))
        run.font.name = typography.heading_font.split(",")[0].strip().strip("'\"")
        name_para.paragraph_format.space_after = Pt(2)

        # Professional title
        title_para = doc.add_paragraph()
        title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = title_para.add_run(header.get("professional_title", ""))
        if design.layout.role_style == "italic":
            run.italic = True
        elif design.layout.role_style == "bold":
            run.bold = True
        elif design.layout.role_style == "accent_color":
            run.font.color.rgb = RGBColor.from_string(color.accent_color.lstrip("#"))
        run.font.size = Pt(typography.headline_size)
        run.font.name = typography.heading_font.split(",")[0].strip().strip("'\"")
        title_para.paragraph_format.space_after = Pt(4)

        # Contact info
        contact_items = []
        for field in ["email", "phone", "location"]:
            if header.get(field):
                contact_items.append(header[field])
        for link in header.get("links", []):
            contact_items.append(link)

        if contact_items:
            contact_para = doc.add_paragraph(" · ".join(contact_items))
            contact_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            contact_para.runs[0].font.size = Pt(typography.contact_size)
            contact_para.runs[0].font.color.rgb = RGBColor.from_string(color.muted_ink.lstrip("#"))
            contact_para.paragraph_format.space_after = Pt(8)

        # Header rule
        if design.layout.header_style in ("accent_rule", "double_rule", "accent_bar"):
            rule_para = doc.add_paragraph()
            rule_para.paragraph_format.space_before = Pt(0)
            rule_para.paragraph_format.space_after = Pt(4)
            # Add bottom border via XML
            pPr = rule_para._p.get_or_add_pPr()
            pBdr = parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="12" w:space="1" w:color="{color.accent_color.lstrip("#")}"/></w:pBdr>')
            pPr.append(pBdr)

    def _fill_cv_docx(self, doc: Document, content: Dict, design: DesignSpec) -> None:
        """Fill CV content with design-aware formatting."""
        typography = design.typography
        color = design.color

        for section in content.get("sections", []):
            # Section title
            sec_para = doc.add_paragraph()
            sec_para.paragraph_format.space_before = Pt(design.spacing.section_gap)
            sec_para.paragraph_format.space_after = Pt(design.spacing.section_title_gap)

            sec_text = section.get("title", "").upper() if design.layout.section_title_case == "uppercase" else section.get("title", "")
            run = sec_para.add_run(sec_text)
            run.bold = True
            run.font.size = Pt(typography.section_title_size)
            run.font.color.rgb = RGBColor.from_string(color.accent_color.lstrip("#"))
            run.font.name = typography.heading_font.split(",")[0].strip().strip("'\"")

            # Section rule
            if design.layout.section_title_style in ("underline", "double_underline"):
                pPr = sec_para._p.get_or_add_pPr()
                border_color = color.accent_color.lstrip("#") if design.layout.section_title_style == "underline" else color.rule_color.lstrip("#")
                pBdr = parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="1" w:color="{border_color}"/></w:pBdr>')
                pPr.append(pBdr)

            # Entries
            for entry in section.get("entries", []):
                # Entry heading
                heading_parts = []
                if entry.get("heading"):
                    heading_parts.append(entry["heading"])
                if entry.get("subheading"):
                    heading_parts.append(entry["subheading"])

                if heading_parts:
                    entry_para = doc.add_paragraph()
                    entry_para.paragraph_format.space_after = Pt(0)

                    # Left side: title | company
                    left_text = " | ".join(heading_parts)
                    run = entry_para.add_run(left_text)
                    run.bold = True
                    run.font.size = Pt(typography.entry_title_size)
                    run.font.name = typography.heading_font.split(",")[0].strip().strip("'\"")

                    # Right side: dates | location (if right-aligned layout)
                    meta_parts = []
                    if entry.get("dates"):
                        meta_parts.append(entry["dates"])
                    if entry.get("location"):
                        meta_parts.append(entry["location"])
                    if meta_parts and design.layout.date_alignment == "right":
                        entry_para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                        run = entry_para.add_run("\t" + " · ".join(meta_parts))
                        run.italic = True
                        run.font.size = Pt(typography.meta_size)
                        run.font.color.rgb = RGBColor.from_string(color.muted_ink.lstrip("#"))

                # Entry meta (if not right-aligned)
                if meta_parts and design.layout.date_alignment != "right":
                    meta_para = doc.add_paragraph(" · ".join(meta_parts))
                    meta_para.runs[0].italic = True
                    meta_para.runs[0].font.size = Pt(typography.meta_size)
                    meta_para.runs[0].font.color.rgb = RGBColor.from_string(color.muted_ink.lstrip("#"))
                    meta_para.paragraph_format.space_after = Pt(0)

                # Entry text
                if entry.get("text"):
                    text_para = doc.add_paragraph(entry["text"])
                    text_para.paragraph_format.space_after = Pt(design.spacing.paragraph_gap)

                # Bullets
                for bullet in entry.get("bullets", []):
                    if bullet.get("text"):
                        bullet_para = doc.add_paragraph(bullet["text"], style="List Bullet")
                        bullet_para.paragraph_format.space_after = Pt(design.spacing.bullet_gap)

    def _fill_cover_docx(self, doc: Document, content: Dict, design: DesignSpec) -> None:
        """Fill cover letter content."""
        typography = design.typography
        color = design.color

        recipient = content.get("recipient", {})
        for field in ["company", "role", "address"]:
            if recipient.get(field):
                doc.add_paragraph(recipient[field])

        if content.get("subject"):
            subj_para = doc.add_paragraph()
            run = subj_para.add_run(f"Re: {content['subject']}")
            run.bold = True

        if recipient.get("salutation"):
            doc.add_paragraph(recipient["salutation"])

        for para in content.get("body", {}).get("paragraphs", []):
            if para.get("text"):
                doc.add_paragraph(para["text"])

        closing = content.get("body", {}).get("closing") or "Sincerely,"
        doc.add_paragraph(closing)
        doc.add_paragraph(header.get("name", ""))

    def _render_txt(self, document_type: str, content: Dict, settings: Dict, title: str) -> RenderedDocument:
        """Render plain text."""
        lines = []
        header = content.get("header", {})

        lines.append(header.get("name", ""))
        lines.append(header.get("professional_title", ""))
        contact = " | ".join(filter(None, [
            header.get("email", ""),
            header.get("phone", ""),
            header.get("location", ""),
        ]))
        if contact:
            lines.append(contact)

        if document_type == "COVER_LETTER":
            recipient = content.get("recipient", {})
            for field in ["company", "role", "address"]:
                if recipient.get(field):
                    lines.append(recipient[field])
            if content.get("subject"):
                lines.append(f"Re: {content['subject']}")
            if recipient.get("salutation"):
                lines.append(recipient["salutation"])
            lines.append("")
            for para in content.get("body", {}).get("paragraphs", []):
                if para.get("text"):
                    lines.append(para["text"])
            lines.append("")
            lines.append(content.get("body", {}).get("closing", "Sincerely,"))
            lines.append(header.get("name", ""))
        else:
            for section in content.get("sections", []):
                lines.append("")
                lines.append(section.get("title", "").upper())
                for entry in section.get("entries", []):
                    heading = " | ".join(filter(None, [entry.get("heading"), entry.get("subheading")]))
                    if heading:
                        lines.append(heading)
                    meta = " · ".join(filter(None, [entry.get("dates"), entry.get("location")]))
                    if meta:
                        lines.append(meta)
                    if entry.get("text"):
                        lines.append(entry["text"])
                    for bullet in entry.get("bullets", []):
                        if bullet.get("text"):
                            lines.append(f"• {bullet['text']}")

        text = "\n".join(lines).strip() + "\n"
        base_name = re.sub(r"[^A-Za-z0-9._-]+", "-", (title or "document").strip()).strip("-.")[:100] or "document"
        return RenderedDocument(
            payload=text.encode("utf-8"),
            content_type="text/plain; charset=utf-8",
            filename=f"{base_name}.txt",
        )

    def _generate_html(self, document_type: str, content: Dict, settings: Dict, design: DesignSpec, family: DesignFamily) -> str:
        """Generate HTML for PDF rendering."""
        typography = design.typography
        color = design.color
        layout = design.layout

        header = content.get("header", {})
        header_html = self._header_html(header, design)

        if document_type == "COVER_LETTER":
            body_html = self._cover_html(content, design)
        else:
            body_html = self._cv_html(content, design)

        # Base CSS with design tokens
        base_css = f"""@page {{
    size: A4;
    margin: {design.spacing.page_margin_top}pt {design.spacing.page_margin_right}pt {design.spacing.page_margin_bottom}pt {design.spacing.page_margin_left}pt;
    @bottom-center {{
        content: counter(page);
        color: {color.muted_ink};
        font-size: 8pt;
        font-family: {typography.body_font};
    }}
}}
* {{ box-sizing: border-box; }}
body {{
    color: {color.primary_ink};
    font-family: {typography.body_font};
    font-size: {typography.body_size}pt;
    line-height: {typography.body_line_height};
    margin: 0;
}}
.document {{
    max-width: {design.layout.max_content_width}mm;
    margin: 0 auto;
    --doc-accent: {color.accent_color};
}}
.header {{
    {self._header_css(design)}
}}
.name {{
    font-size: {typography.name_size}pt;
    letter-spacing: {typography.name_tracking};
    font-weight: {typography.name_weight};
    color: {color.primary_ink};
    margin: 0;
    font-family: {typography.heading_font};
}}
.role {{
    color: {color.accent_color if layout.role_style == 'accent_color' else color.primary_ink};
    font-size: {typography.headline_size}pt;
    font-weight: {typography.section_weight};
    margin-top: 2px;
    font-family: {typography.heading_font};
    {f'font-style: italic;' if layout.role_style == 'italic' else ''}
    {f'font-weight: bold;' if layout.role_style == 'bold' else ''}
}}
.contact {{
    color: {color.muted_ink};
    font-size: {typography.contact_size}pt;
    margin-top: 5px;
}}
.contact a {{ color: inherit; text-decoration: none; }}
.section {{
    break-inside: avoid;
    margin: 0 0 {design.spacing.section_gap}pt;
}}
.section-title {{
    color: {color.accent_color};
    font-size: {typography.section_title_size}pt;
    font-weight: {typography.section_weight};
    letter-spacing: {typography.section_tracking};
    margin: 0 0 {design.spacing.section_title_gap}pt;
    padding-bottom: 2px;
    font-family: {typography.heading_font};
    text-transform: {layout.section_title_case};
    {self._section_title_css(design)}
}}
.entry {{
    break-inside: avoid;
    margin: 0 0 {design.spacing.entry_gap}pt;
}}
.entry-head {{
    display: flex;
    justify-content: space-between;
    gap: 12px;
    font-weight: {typography.bold_weight};
}}
.entry-sub {{
    color: {color.secondary_ink};
    font-weight: 600;
}}
.entry-meta {{
    color: {color.muted_ink};
    font-size: {typography.meta_size}pt;
    white-space: nowrap;
    font-family: {typography.mono_font if layout.contact_style == 'mono' else typography.body_font};
}}
p {{ margin: {design.spacing.paragraph_gap}pt 0; }}
ul {{ margin: {design.spacing.bullet_gap}pt 0 0 15px; padding: 0; }}
li {{ margin: 1.5px 0; }}
.cover {{ font-size: {typography.body_size}pt; line-height: 1.5; }}
.recipient {{ margin-bottom: 13px; }}
.subject {{ font-weight: 700; margin: 10px 0; }}
"""

        return f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
{base_css}
</style></head><body><main class="document tpl-{family.value}">{header_html}{body_html}</main></body></html>"""

    def _header_html(self, header: Dict, design: DesignSpec) -> str:
        layout = design.layout
        contact_items = [header.get("email"), header.get("phone"), header.get("location")] + header.get("links", [])
        contact = " · ".join(filter(None, contact_items))

        header_class = layout.header_style
        return f"<header class=\"header {header_class}\"><h1 class=\"name\">{escape(header.get('name', ''))}</h1><div class=\"role\">{escape(header.get('professional_title', ''))}</div><div class=\"contact\">{escape(contact)}</div></header>"

    def _header_css(self, design: DesignSpec) -> str:
        layout = design.layout
        color = design.color

        styles = {
            "standard": f"border-bottom: 2px solid {color.accent_color}; padding: 0 0 8px; margin-bottom: 11px;",
            "accent_rule": f"border-bottom: 3px solid {color.accent_color}; padding: 0 0 8px; margin-bottom: 11px;",
            "double_rule": f"border-bottom: 1px solid {color.accent_color}; box-shadow: 0 2px 0 -1px {color.accent_color}; padding-bottom: 7px; margin-bottom: 11px;",
            "tinted_block": f"background: {color.accent_light}; border-left: 4px solid {color.accent_color}; border-bottom: none; padding: 9px 11px; margin-bottom: 11px;",
            "left_bar": f"border-left: 4px solid {color.accent_color}; padding: 8px 12px; margin-bottom: 11px;",
            "accent_bar": f"background: {color.accent_light}; border-left: 5px solid {color.accent_color}; border-bottom: none; padding: 10px 12px; margin-bottom: 11px;",
            "hairline": f"border-bottom: 1px solid #cccccc; padding-bottom: 6px; margin-bottom: 10px;",
            "accent_bar": f"background: {color.accent_light}; border-left: 5px solid {color.accent_color}; border-bottom: none; padding: 10px 12px; margin-bottom: 11px;",
        }
        return styles.get(design.layout.header_style, styles["standard"])

    def _section_title_css(self, design: DesignSpec) -> str:
        layout = design.layout
        color = design.color

        styles = {
            "underline": f"border-bottom: 1px solid {color.rule_color};",
            "double_underline": f"border-bottom: 2px solid {color.accent_color};",
            "left_bar": f"border-bottom: none; border-left: 3px solid {color.accent_color}; padding: 0 0 0 7px;",
            "tinted_bg": f"background: {color.accent_light}; border-bottom: none; padding: 3px 7px; margin-left: -7px;",
            "uppercase_tracked": f"letter-spacing: 0.14em; border-bottom: 1px solid {color.rule_color};",
        }
        return styles.get(layout.section_title_style, styles["underline"])

    def _cv_html(self, content: Dict, design: DesignSpec) -> str:
        pieces = []
        for section in content.get("sections", []):
            entries = []
            for entry in section.get("entries", []):
                heading = escape(entry.get("heading", ""))
                subheading = escape(entry.get("subheading", ""))
                dates = escape(entry.get("dates", ""))
                location = escape(entry.get("location", ""))

                head_left = f"<span>{heading}" + (f" <span class=\"entry-sub\">| {subheading}</span>" if subheading else "") + "</span>"
                head_right = " · ".join(item for item in (dates, location) if item)
                text = self._paragraphs(escape(entry.get("text", "")))
                bullets = "".join(f"<li>{escape(bullet.get('text', ''))}</li>" for bullet in entry.get("bullets", []) if bullet.get("text"))

                entries.append(f"<article class=\"entry\"><div class=\"entry-head\">{head_left}<span class=\"entry-meta\">{head_right}</span></div>{text}{f'<ul>{bullets}</ul>' if bullets else ''}</article>")

            if entries:
                pieces.append(f"<section class=\"section\"><h2 class=\"section-title\">{escape(section.get('title', ''))}</h2>{''.join(entries)}</section>")

        return "".join(pieces)

    def _cover_html(self, content: Dict, design: DesignSpec) -> str:
        recipient = content.get("recipient", {})
        recipient_html = "<br>".join(escape(recipient.get(key, "")) for key in ("company", "role", "address") if recipient.get(key))
        body = "".join(f"<p>{escape(item.get('text', ''))}</p>" for item in content.get("body", {}).get("paragraphs", []) if item.get("text"))
        subject = escape(content.get("subject", ""))
        salutation = escape(recipient.get("salutation", ""))
        closing = escape(content.get("body", {}).get("closing", "Sincerely,"))
        signature = escape(content.get("header", {}).get("name", ""))

        subject_html = f'<div class="subject">Re: {subject}</div>' if subject else ''
        salutation_html = f'<p>{salutation}</p>' if salutation else ''

        return f"<article class=\"cover\"><div class=\"recipient\">{recipient_html}</div>{subject_html}{salutation_html}{body}<p>{closing}<br>{signature}</p></article>"

    def _paragraphs(self, text: str) -> str:
        return "".join(f"<p>{escape(paragraph)}</p>" for paragraph in text.split("\n") if paragraph.strip())

    def _generate_pdf_css(self, design: DesignSpec) -> str:
        """Generate additional CSS for PDF-specific rendering."""
        typography = design.typography
        return f"""
/* PDF-specific enhancements */
@page {{
    margin: {design.spacing.page_margin_top}pt {design.spacing.page_margin_right}pt {design.spacing.page_margin_bottom}pt {design.spacing.page_margin_left}pt;
}}
.section {{ break-inside: avoid; }}
.entry {{ break-inside: avoid; }}
h2.section-title {{ break-after: avoid; }}
/* Prevent widows/orphans */
p {{ orphans: 3; widows: 3; }}
li {{ orphans: 3; widows: 3; }}
"""

    def _quality_check(self, rendered: RenderedDocument, design: DesignSpec, format: str) -> Dict[str, Any]:
        """Run quality checks on rendered document."""
        inspector = VisualQualityInspector(design)
        issues = []

        if format == "pdf":
            page_count, pdf_issues = inspector.inspect_pdf(rendered.payload)
            if rendered.page_count is None:
                rendered.page_count = page_count
            issues.extend([{
                "type": i.type,
                "severity": i.severity,
                "page": i.page,
                "description": i.description,
                "suggestion": i.suggestion,
            } for i in pdf_issues])

            docx_issues = inspector.inspect_docx(rendered.payload) if format == "docx" else []

        elif format == "docx":
            docx_issues = inspector.inspect_docx(rendered.payload)
            issues.extend([{
                "type": i.type,
                "severity": i.severity,
                "page": i.page,
                "description": i.description,
                "suggestion": i.suggestion,
            } for i in docx_issues])

        return {
            "issues": issues,
            "issue_count": len(issues),
            "critical_count": len([i for i in issues if i.get("severity") == "error"]),
            "passed": len([i for i in issues if i.get("severity") == "error"]) == 0,
        }

    def _attempt_fix(self, content: Dict, issues: List[Dict], design: DesignSpec) -> Dict:
        """Attempt to fix content based on quality issues."""
        # For now, return content as-is
        # In production, could adjust spacing, split sections, etc.
        return content


def render_document(
    document_type: str,
    content: Dict[str, Any],
    settings: Dict[str, Any],
    title: str,
    format: str,
    design_family: Optional[str] = None,
    profession: Optional[str] = None,
    seniority: Optional[str] = None,
) -> RenderedDocument:
    """Convenience function for document rendering."""
    renderer = EnhancedDocumentRenderer()
    return renderer.render(
        document_type=document_type,
        content=content,
        settings=settings,
        title=title,
        format=format,
        design_family=design_family,
        profession=profession,
        seniority=seniority,
    )