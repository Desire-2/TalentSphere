"""Regression tests for the corrupted CV sample ``resume (1).pdf``.

The sample had data-level corruption (embedded bullet/check glyphs, PDF
``(cid:127)`` artifacts, concatenated role/company/date fields, duplicated
roles across aliases sections, duplicated certifications) plus renderer CSS
that risked overlapping entry headers and font-kerning extraction splits.
These tests pin the normalisation, AI-validation and renderer safeguards.
"""

from __future__ import annotations

from copy import deepcopy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config.resume_intelligence import RI_SECTION_TYPES
from src.services.career_agent.export import CareerDocumentRenderer
from src.services.career_agent.prompts.cv_content import build_cv_content_prompt
from src.services.career_agent.schemas import validate_document_content
from src.services.resume_intelligence.parser import normalize_resume_content
from src.services.resume_intelligence.text import sanitize_text, split_text_fragments


def _bullet(entry_id: str, index: int, text: str) -> dict:
    return {
        "id": f"{entry_id}-b{index}",
        "text": text,
        "evidence_ids": ["ev_1"],
    }


def _entry(
    entry_id: str,
    *,
    heading: str = "",
    subheading: str = "",
    dates: str = "",
    location: str = "",
    text: str = "",
    bullets: list[str] | None = None,
    evidence_ids: list[str] | None = None,
) -> dict:
    return {
        "id": entry_id,
        "heading": heading,
        "subheading": subheading,
        "dates": dates,
        "location": location,
        "text": text,
        "bullets": [
            _bullet(entry_id, index, value)
            for index, value in enumerate(bullets or [], start=1)
        ],
        "evidence_ids": ["ev_1"] if evidence_ids is None else evidence_ids,
    }


def _corrupted_cv() -> dict:
    """Structured content mirroring the defects extracted from the bad PDF."""
    return {
        "document_type": "CV",
        "header": {
            "name": "DESIRE BIKORIMANA",
            "professional_title": "",
            "email": "bikorimanadesire@yahoo.com",
            "phone": "+250780784924",
            "location": "Western Province, Rwanda",
            "links": [],
        },
        "sections": [
            {
                "id": "s1",
                "type": "experience",
                "title": "WORK EXPERIENCE",
                "entries": [
                    _entry(
                        "e1",
                        heading="Digital Ambassador | Rwanda Information Society Authority (RISA",
                        dates="Feb 2025 - Apr 2026",
                        bullets=["Trained over 200 citizens in digital literacy"],
                    ),
                    _entry(
                        "e2",
                        heading="Environmental Conservation Intern | Nature Rwanda",
                        dates="Apr 2023 - Dec 2023",
                        location="Musanze, Rwanda | \u2713 Conducted bird surveys",
                        bullets=[
                            "\u2713 Conducted bird surveys around Lake Karago and prepared field reports"
                        ],
                    ),
                    _entry(
                        "e3",
                        dates="Feb 2020 - Jul 2020 \u00b7 Ministry of Local Government (MINALOC",
                        text=(
                            "\u2022 planning. \u2022 \u2713 Engaged community members on environmental "
                            "practices \u2022 Nyabihu District, Rwanda \u2022 \u2713 Conducted household surveys"
                        ),
                    ),
                ],
            },
            {
                "id": "s2",
                "type": "volunteer",
                "title": "COMMUNITY ENGAGEMENT AND VOLUNTEER EXPERIENCE",
                "entries": [
                    _entry(
                        "e4",
                        heading="Member, Commission on Education and Communication",
                        subheading="International Union for Conservation of",
                        dates="Jan 2021 - Nov 2025",
                        location="\u2022 Remote",
                        bullets=["\u2022 \u2713 Contributed to biodiversity awareness activities"],
                    ),
                    _entry(
                        "e5",
                        heading="Volunteer, Environmental Education",
                        subheading="Green School Project | Partners for Conservation",
                        dates="Jan 2023",
                        location="Musanze, Rwanda",
                        bullets=["\u2713 Facilitated environmental awareness sessions"],
                    ),
                    _entry(
                        "e14",
                        dates="May 2021 - Jul 2021 \u00b7 Rwanda Biomedical Centre (RBC",
                        location="Nyabihu, Rwanda",
                        text="\u2022 Guided community members through the vaccine-registration process",
                    ),
                ],
            },
            {
                "id": "s3",
                "type": "teaching_experience",
                "title": "TEACHING AND FACILITATION EXPERIENCE",
                "entries": [
                    _entry(
                        "e6",
                        heading="Instructor",
                        subheading="AfriT ech Bridge \u00b7 Rwanda",
                        dates="Mar 2025 - Apr 2026",
                        bullets=["(cid:127) T aught technical and digital skills courses"],
                    ),
                    _entry(
                        "e7",
                        heading="Digital Ambassador",
                        subheading="Rwanda Information Society Authority (RISA) \u00b7 Western Province, Rwanda",
                        dates="Feb 2025 - Apr 2026",
                        bullets=[
                            "Trained over 200 citizens in digital literacy and use of e-government services"
                        ],
                    ),
                    _entry(
                        "e8",
                        heading="Volunteer, Environmental Education (Green School Project)",
                        subheading="Partners for Conservation",
                        dates="Jan 2023 - Apr 2023",
                        location="Musanze, Rwanda",
                        bullets=["Ran environmental awareness sessions for over 100 students"],
                    ),
                ],
            },
            {
                "id": "s4",
                "type": "community_and_field_experience",
                "title": "COMMUNITY AND FIELD EXPERIENCE",
                "entries": [
                    _entry(
                        "e9",
                        heading="Field T echnician",
                        subheading="ARCOS Network \u00b7 Rutsiro District",
                        dates="Nov 2025 - Mar 2026",
                        bullets=["(cid:127) Recorded every planted tree"],
                    ),
                    _entry(
                        "e10",
                        heading="Environmental Conservation Intern",
                        subheading="Nature Rwanda",
                        dates="Apr 2023 - Dec 2023",
                        location="Musanze, Rwanda",
                        bullets=["Engaged local community members"],
                    ),
                    _entry(
                        "e11",
                        heading="Enumerator",
                        subheading="MINALOC",
                        dates="Feb 2020 - Jul 2020",
                        location="Nyabihu District",
                        bullets=["Conducted household surveys"],
                    ),
                    _entry(
                        "e12",
                        heading="COVID-19 Vaccine Registration",
                        subheading="Rwanda Biomedical Centre",
                        dates="May 2021 - Jul 2021",
                        location="Nyabihu",
                        bullets=["Helped community members through the vaccine registration process"],
                    ),
                    _entry(
                        "e13",
                        heading="Member, Commission on Education and Communication",
                        subheading="IUCN \u00b7 Remote",
                        dates="Jan 2021 - Nov 2025",
                        location="Remote",
                        bullets=["Contributed to 3 biodiversity awareness campaigns"],
                    ),
                ],
            },
            {
                "id": "s5",
                "type": "certifications",
                "title": "CERTIFICATIONS",
                "entries": [
                    _entry(
                        "c1",
                        heading="Environmental DNA and Ecological Network Analysis",
                        subheading="African Parks and Akagera National Park, Aug",
                        dates="Jan 2024",
                    ),
                    _entry(
                        "c2",
                        heading="Environmental DNA and Ecological Network Analysis",
                        subheading="African Parks and Akagera National Park",
                        dates="Aug Jan 2024",
                    ),
                    _entry(
                        "c3",
                        heading="Full Stack Software Engineering",
                        subheading="ALX Africa",
                        dates="Jan 2024",
                    ),
                ],
            },
            {
                "id": "s6",
                "type": "soft_skills",
                "title": "SOFT SKILLS",
                "entries": [
                    _entry(
                        "sk1",
                        text=(
                            "Facilitation and training \u00b7 Online learning platforms (LMS) \u00b7 "
                            "community engagement \u00b7, Smartphone data tools"
                        ),
                    )
                ],
            },
            {
                "id": "s7",
                "type": "custom",
                "title": "Teaching and Facilitation Experience",
                "entries": [
                    _entry(
                        "e6-dup",
                        heading="Instructor",
                        subheading="AfriT ech Bridge \u00b7 Rwanda",
                        dates="Mar 2025 - Apr 2026",
                        bullets=["T aught technical and digital skills courses"],
                    )
                ],
            },
        ],
    }


def _all_headings(document: dict) -> list[str]:
    return [
        entry["heading"]
        for section in document["sections"]
        for entry in section["entries"]
        if entry.get("heading")
    ]


def test_sanitize_text_strips_pdf_and_glyph_artifacts():
    cleaned = sanitize_text(
        "\u2022 planning. \u2022 \u2713 Engaged community members on environmental practices"
    )
    assert cleaned == "planning. Engaged community members on environmental practices"
    assert sanitize_text("(cid:127) T aught technical and digital skills") == (
        "T aught technical and digital skills"
    )
    assert sanitize_text("community engagement \u00b7, Smartphone data tools") == (
        "community engagement, Smartphone data tools"
    )
    assert sanitize_text("Valid \ufffd value") == "Valid value"
    # Mojibake bullet/check sequences are removed rather than printed literally.
    assert "\u2022" not in sanitize_text("\u00e2\u20ac\u00a2 item")
    assert "\u2713" not in sanitize_text("\u00e2\u0153\u201c item")

    fragments = split_text_fragments(
        "\u2022 planning. \u2022 \u2713 Engaged community members"
    )
    assert fragments == ["planning.", "Engaged community members"]


def test_parser_normalizes_and_dedupes_bad_pdf_content():
    content = normalize_resume_content(_corrupted_cv())
    sections = content["sections"]
    by_type = {section["type"]: section for section in sections}

    assert set(by_type) == {"experience", "volunteer", "certifications", "soft_skills"}
    assert len(sections) == 4
    assert by_type["experience"]["title"] == "Work Experience"
    assert by_type["volunteer"]["title"] == "Volunteer Experience"
    assert by_type["soft_skills"]["title"] == "Soft Skills"

    # Alias/duplicate sections were merged and duplicate roles collapsed once.
    headings = _all_headings(content)
    assert len(headings) == len(set(headings))
    for unique_heading in (
        "Digital Ambassador",
        "Environmental Conservation Intern",
        "Enumerator",
        "Instructor",
        "Field T echnician",
        "COVID-19 Vaccine Registration",
        "Member, Commission on Education and Communication",
        "Volunteer, Environmental Education (Green School Project)",
        "Environmental DNA and Ecological Network Analysis",
    ):
        assert headings.count(unique_heading) == 1
    assert not any(
        heading.startswith("Volunteer, Environmental Education")
        for heading in headings
        if heading != "Volunteer, Environmental Education (Green School Project)"
    )
    assert len(by_type["experience"]["entries"]) == 6
    assert len(by_type["volunteer"]["entries"]) == 2
    assert len(by_type["certifications"]["entries"]) == 2

    # Concatenated role/date/location metadata was split into proper fields.
    experience = {entry["heading"]: entry for entry in by_type["experience"]["entries"]}
    ambassador = experience["Digital Ambassador"]
    assert ambassador["subheading"] == "Rwanda Information Society Authority (RISA)"
    assert ambassador["location"] == "Western Province, Rwanda"
    assert ambassador["dates"] == "Feb 2025 - Apr 2026"
    assert len(ambassador["bullets"]) == 1
    assert "use of e-government services" in ambassador["bullets"][0]["text"]

    intern = experience["Environmental Conservation Intern"]
    assert intern["subheading"] == "Nature Rwanda"
    assert intern["location"] == "Musanze, Rwanda"
    assert all("\u2713" not in bullet["text"] for bullet in intern["bullets"])
    assert not any(
        bullet["text"].strip() == "Conducted bird surveys" for bullet in intern["bullets"]
    )

    enumerator = experience["Enumerator"]
    assert enumerator["dates"] == "Feb 2020 - Jul 2020"
    assert "Ministry of Local Government (MINALOC" in enumerator["subheading"]
    assert enumerator["location"] == "Nyabihu District, Rwanda"
    assert any("Conducted household surveys" in b["text"] for b in enumerator["bullets"])

    instructor = experience["Instructor"]
    assert instructor["subheading"] == "AfriT ech Bridge"
    assert instructor["location"] == "Rwanda"
    assert len(instructor["bullets"]) == 1

    technician = experience["Field T echnician"]
    assert technician["subheading"] == "ARCOS Network"
    assert technician["location"] == "Rutsiro District"

    vaccine = experience["COVID-19 Vaccine Registration"]
    assert vaccine["subheading"] == "Rwanda Biomedical Centre (RBC"
    assert vaccine["dates"] == "May 2021 - Jul 2021"
    assert vaccine["location"] == "Nyabihu, Rwanda"

    volunteer = {entry["heading"]: entry for entry in by_type["volunteer"]["entries"]}
    green_school = volunteer["Volunteer, Environmental Education (Green School Project)"]
    assert green_school["dates"] == "Jan 2023 - Apr 2023"
    assert len(green_school["bullets"]) == 2

    iucn = volunteer["Member, Commission on Education and Communication"]
    assert iucn["location"] == "Remote"
    assert len(iucn["bullets"]) == 2

    certs = {entry["heading"]: entry for entry in by_type["certifications"]["entries"]}
    dna = certs["Environmental DNA and Ecological Network Analysis"]
    assert dna["subheading"] == "African Parks and Akagera National Park"
    assert dna["dates"] == "Jan 2024"

    skills_text = by_type["soft_skills"]["entries"][0]["text"]
    assert "community engagement, Smartphone data tools" in skills_text

    serialized = json.dumps(content, ensure_ascii=False)
    for artifact in ("\u2022", "\u2713", "(cid:", "\ufffd", "\u00b7,"):
        assert artifact not in serialized


def test_normalizer_preserves_all_section_types_including_custom():
    content = {
        "header": {"name": "Aline"},
        "sections": [
            {
                "id": f"s{index}",
                "type": section_type,
                "title": (
                    "Volunteer Societies"
                    if section_type == "custom"
                    else section_type.replace("_", " ").title()
                ),
                "entries": [
                    {
                        "id": f"e{index}",
                        "heading": f"Item for {section_type}",
                        "text": f"Content for {section_type}.",
                        "bullets": [],
                    }
                ],
            }
            for index, section_type in enumerate(RI_SECTION_TYPES)
        ],
    }
    normalized = normalize_resume_content(content)
    assert {section["type"] for section in normalized["sections"]} == set(RI_SECTION_TYPES)
    custom = next(section for section in normalized["sections"] if section["type"] == "custom")
    assert custom["title"] == "Volunteer Societies"
    assert normalize_resume_content({"header": {}, "sections": []})["sections"] == []


def test_validator_sanitizes_and_dedupes_ai_cv_content():
    document = validate_document_content(
        deepcopy(_corrupted_cv()),
        allowed_evidence_ids={"ev_1"},
        document_type="CV",
    )
    sections = document["sections"]
    by_type = {section["type"]: section for section in sections}
    assert set(by_type) <= set(RI_SECTION_TYPES)
    assert set(by_type) == {"experience", "volunteer", "certifications", "soft_skills"}
    assert by_type["experience"]["title"] == "Work Experience"
    assert by_type["volunteer"]["title"] == "Volunteer Experience"

    headings = _all_headings(document)
    assert len(headings) == len(set(headings))
    assert headings.count("Digital Ambassador") == 1
    assert headings.count("Environmental Conservation Intern") == 1
    assert headings.count("Member, Commission on Education and Communication") == 1
    assert headings.count("Volunteer, Environmental Education (Green School Project)") == 1
    assert headings.count("Environmental DNA and Ecological Network Analysis") == 1
    assert not any("Teaching and Facilitation" in heading for heading in headings)

    serialized = json.dumps(document, ensure_ascii=False)
    for artifact in ("\u2022", "\u2713", "(cid:", "\ufffd", "\u00b7,"):
        assert artifact not in serialized

    for section in sections:
        assert section["title"] not in {
            "TEACHING AND FACILITATION EXPERIENCE",
            "COMMUNITY AND FIELD EXPERIENCE",
        }
        for entry in section["entries"]:
            assert entry["evidence_ids"] == ["ev_1"]
            assert len(entry["bullets"]) <= 6
            for bullet in entry["bullets"]:
                assert bullet["evidence_ids"] == ["ev_1"]
                assert len(bullet["text"]) <= 300
            assert len(entry["text"]) <= 480

    experience = {entry["heading"]: entry for entry in by_type["experience"]["entries"]}
    assert experience["Digital Ambassador"]["location"] == "Western Province, Rwanda"
    assert experience["Enumerator"]["dates"] == "Feb 2020 - Jul 2020"
    assert experience["Enumerator"]["location"] == "Nyabihu District, Rwanda"
    certs = {entry["heading"]: entry for entry in by_type["certifications"]["entries"]}
    assert certs["Environmental DNA and Ecological Network Analysis"]["subheading"] == (
        "African Parks and Akagera National Park"
    )
    assert certs["Environmental DNA and Ecological Network Analysis"]["dates"] == "Jan 2024"


def test_renderer_html_is_hardened_and_deduplicated():
    renderer = CareerDocumentRenderer()
    html = renderer._html(
        "CV",
        deepcopy(_corrupted_cv()),
        {"template_key": "modern_professional"},
    )

    # Safe block layout: no flex entry header, no nowrap metadata overlap.
    assert "display: flex" not in html
    assert ".entry-head { display: block" in html
    assert ".entry-title { display: block" in html
    assert ".entry-meta { display: block" in html
    assert "white-space: nowrap" not in html
    assert ".section { margin: 0 0 10px; }" in html
    assert ".entry { break-inside: avoid" in html
    assert ".section-title" in html and "break-after: avoid" in html

    # Kerning/ligature/extraction and wrapping safeguards plus fallback fonts.
    assert "font-kerning: none" in html
    assert "font-variant-ligatures: none" in html
    assert "hyphens: none" in html
    assert "overflow-wrap: break-word" in html
    assert 'font-family: "Liberation Sans", "DejaVu Sans"' in html

    # No duplicated roles/certifications or extraction glyphs in rendered HTML.
    assert html.count("Digital Ambassador") == 1
    assert html.count("Environmental Conservation Intern") == 1
    assert html.count("Member, Commission on Education and Communication") == 1
    assert html.count("Volunteer, Environmental Education (Green School Project)") == 1
    assert html.count("Environmental DNA and Ecological Network Analysis") == 1
    for artifact in ("\u2022", "\u2713", "(cid:", "\ufffd", "\u00b7,"):
        assert artifact not in html
    assert "community engagement, Smartphone data tools" in html

    executive_html = renderer._html(
        "CV",
        deepcopy(_corrupted_cv()),
        {"template_key": "executive"},
    )
    assert "Georgia" in executive_html
    assert "Liberation Serif" in executive_html and "DejaVu Serif" in executive_html

    technical_html = renderer._html(
        "CV",
        deepcopy(_corrupted_cv()),
        {"template_key": "technical"},
    )
    assert "Courier New" in technical_html
    assert "Liberation Mono" in technical_html and "DejaVu Sans Mono" in technical_html

    academic_html = renderer._html(
        "CV",
        deepcopy(_corrupted_cv()),
        {"template_key": "academic_research"},
    )
    assert "Cambria" in academic_html
    assert "Liberation Serif" in academic_html and "DejaVu Serif" in academic_html


def test_renderer_txt_export_uses_normalized_content():
    renderer = CareerDocumentRenderer()
    result = renderer.render(
        document_type="CV",
        content=deepcopy(_corrupted_cv()),
        settings={"template_key": "modern_professional"},
        title="Desire CV",
        format="txt",
    )
    text = result.payload.decode("utf-8")
    assert text.count("Digital Ambassador") == 1
    assert text.count("Environmental Conservation Intern") == 1
    assert text.count("Environmental DNA and Ecological Network Analysis") == 1
    for artifact in ("\u2713", "(cid:", "\ufffd", "\u00b7,"):
        assert artifact not in text


def test_cv_prompt_states_section_dedupe_and_plain_text_rules():
    prompt = build_cv_content_prompt({}, {}, {})[0]["content"]
    assert "one_page = at most 500 body words" in prompt
    assert "25 words" in prompt
    assert "Use each section type at most once." in prompt
    assert "Place every role, degree, certification, and project in exactly one section" in prompt
    assert "Teaching and Facilitation Experience" in prompt
    assert "Never put literal bullet, checkmark, or PDF artifacts" in prompt
    assert "(cid:127)" in prompt
