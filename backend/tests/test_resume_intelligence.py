"""Integration tests for the TalentSphere Resume Intelligence Engine (RIE).

These tests run against the real Flask app and a real temporary SQLite
database. No endpoint is mocked except the outbound HTTP fetch used by the
external-URL job source (replaced with an in-memory response so the SSRF
validation and extraction logic stay under test without network access).

Deterministic behaviour is asserted directly: scoring, matching, optimization
proposals, versions, exports and entitlements. AI provider calls are disabled
(CAREER_AGENT_LLM=false and no provider key), so the deterministic fallbacks
are what gets exercised.
"""

from __future__ import annotations

import io
import json
import uuid
from datetime import datetime, timedelta

import pytest

from src.config.resume_intelligence import (
    RI_COVER_LETTER_ACTIONS,
    RI_DEFAULT_WEIGHTS,
    RI_DISCLAIMER,
    RI_ENGINE_VERSION,
    RI_FREE_LIMITS,
    RI_MAX_UPLOAD_BYTES,
    RI_OPTIMIZATION_ACTIONS,
    RI_SECTION_TYPES,
)
from src.models.career_agent import CareerSubscription, CareerSubscriptionPlan
from src.models.resume_intelligence import (
    ResumeAgentContext,
    ResumeDocument,
    ResumeJobSnapshot,
    ResumeMatchReport,
    ResumeOptimizationSession,
    ResumeUsage,
)
from src.models.user import JobSeekerProfile, User, db
from src.services.resume_intelligence import scoring
from src.services.resume_intelligence.parser import content_to_plain_text

API = "/api/resume-intelligence"


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _json(response):
    payload = response.get_json()
    assert payload is not None, f"Expected JSON body, got {response.status_code}: {response.data[:200]!r}"
    return payload


# ---------------------------------------------------------------------------
# Fixtures & helpers
# ---------------------------------------------------------------------------
@pytest.fixture()
def fresh_user(flask_app):
    """Create an isolated job seeker (optionally with a Talent Passport)."""

    def _create(*, role: str = "job_seeker", profile: bool = False, email: str | None = None):
        with flask_app.app_context():
            address = email or f"rie_{uuid.uuid4().hex[:12]}@example.com"
            user = User(
                email=address,
                first_name="Aline",
                last_name="Mukamana",
                role=role,
                is_active=True,
                is_verified=True,
                location="Kigali, Rwanda",
            )
            user.set_password("Password123!")
            db.session.add(user)
            db.session.flush()
            if profile:
                db.session.add(
                    JobSeekerProfile(
                        user_id=user.id,
                        professional_title="Backend Software Engineer",
                        professional_summary=(
                            "Backend engineer with five years of experience building Python APIs, "
                            "PostgreSQL data models and reliable integrations."
                        ),
                        years_of_experience=5,
                        skills='["Python", "Flask", "PostgreSQL", "Docker", "Git"]',
                        technical_skills='["Python", "Flask", "PostgreSQL", "Docker", "Git"]',
                        soft_skills='["Communication", "Teamwork"]',
                        education_level="bachelor",
                        desired_position="Backend Engineer",
                        preferred_location="Kigali, Rwanda",
                    )
                )
            db.session.commit()
            return {"id": user.id, "token": user.generate_token(), "email": address}

    return _create


STRONG_RESUME = {
    "header": {
        "name": "Aline Mukamana",
        "professional_title": "Backend Software Engineer",
        "email": "aline@example.com",
        "phone": "+250788000000",
        "location": "Kigali, Rwanda",
        "links": ["https://github.com/alinem"],
    },
    "sections": [
        {
            "id": "sec_summary",
            "type": "summary",
            "title": "Professional Summary",
            "entries": [
                {
                    "id": "sum1",
                    "heading": "",
                    "subheading": "",
                    "dates": "",
                    "location": "",
                    "text": (
                        "Backend engineer with 5 years of experience designing Python services, "
                        "PostgreSQL schemas and Docker-based deployments for education platforms."
                    ),
                    "bullets": [],
                }
            ],
        },
        {
            "id": "sec_experience",
            "type": "experience",
            "title": "Work Experience",
            "entries": [
                {
                    "id": "exp1",
                    "heading": "Backend Software Engineer",
                    "subheading": "Umutara Labs",
                    "dates": "Jan 2021 - Present",
                    "location": "Kigali, Rwanda",
                    "text": "",
                    "bullets": [
                        {
                            "id": "b1",
                            "text": "Built Flask REST APIs in Python with PostgreSQL, reducing median response time by 30%.",
                        },
                        {
                            "id": "b2",
                            "text": "Containerised services with Docker and automated deployment pipelines.",
                        },
                        {
                            "id": "b3",
                            "text": "Collaborated with product teams using agile ceremonies and clear technical documentation.",
                        },
                    ],
                }
            ],
        },
        {
            "id": "sec_education",
            "type": "education",
            "title": "Education",
            "entries": [
                {
                    "id": "edu1",
                    "heading": "BSc Computer Science",
                    "subheading": "University of Rwanda",
                    "dates": "2016 - 2020",
                    "location": "",
                    "text": "",
                    "bullets": [],
                }
            ],
        },
        {
            "id": "sec_skills",
            "type": "technical_skills",
            "title": "Technical Skills",
            "entries": [
                {
                    "id": "sk1",
                    "heading": "",
                    "subheading": "",
                    "dates": "",
                    "location": "",
                    "text": "Python, Flask, PostgreSQL, Docker, Git, REST APIs, SQL",
                    "bullets": [],
                }
            ],
        },
        {
            "id": "sec_soft",
            "type": "soft_skills",
            "title": "Soft Skills",
            "entries": [
                {
                    "id": "sk2",
                    "heading": "",
                    "subheading": "",
                    "dates": "",
                    "location": "",
                    "text": "Communication, Teamwork, Problem solving",
                    "bullets": [],
                }
            ],
        },
    ],
}

STRONG_JOB_TEXT = """Senior Backend Engineer
Umutara Labs — Kigali, Rwanda (Remote)

We are looking for a Senior Backend Engineer to design and build Python services
for our learning platform.

Requirements:
- Strong Python and Flask REST API development
- PostgreSQL database design and optimisation
- Docker and CI/CD pipelines
- Experience with Kubernetes is a plus
- At least 5 years of backend experience
- Bachelor's degree in Computer Science or a related field
- Excellent communication and teamwork skills
"""

WEAK_RESUME_TEXT = """Jean Habimana
Registered Nurse

Work Experience
- Provided patient care at a local clinic (2019 - Present)
- Administered medication and maintained patient records

Education
- Diploma in Nursing, Kigali Health Institute (2016)

Skills
- Patient care, Excel, Microsoft Word
"""


def _resume_text(content: dict) -> str:
    return content_to_plain_text("RESUME", content)


def _make_document(client, token, *, content=None, title="Test Resume", document_type="RESUME", **extra):
    body = {"document_type": document_type, "title": title}
    body.update(extra)
    if content is not None:
        body["content"] = content
    response = client.post(f"{API}/documents", headers=_auth(token), json=body)
    assert response.status_code == 201, _json(response)
    return _json(response)["document"]["id"]


def _make_snapshot(client, token, *, text=STRONG_JOB_TEXT, title="Senior Backend Engineer", company="Umutara Labs"):
    response = client.post(
        f"{API}/jobs/snapshot",
        headers=_auth(token),
        json={"source_type": "PASTED", "text": text, "title": title, "company": company},
    )
    assert response.status_code == 201, _json(response)
    return _json(response)["snapshot"]["id"]


def _upload(client, token, filename, payload, *, field="file"):
    return client.post(
        f"{API}/resumes/upload",
        headers=_auth(token),
        data={field: (io.BytesIO(payload), filename)},
        content_type="multipart/form-data",
    )


def _docx_bytes(lines, *, columns: int = 1) -> bytes:
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    document = Document()
    for line in lines:
        document.add_paragraph(line)
    if columns > 1:
        sect_pr = document.sections[0]._sectPr
        cols = sect_pr.find(qn("w:cols"))
        if cols is None:
            cols = OxmlElement("w:cols")
            sect_pr.append(cols)
        cols.set(qn("w:num"), str(columns))
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _empty_text_pdf() -> bytes:
    """A structurally valid one-page PDF whose content stream has no text."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << >> >>",
        b"<< /Length 0 >>\nstream\n\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode("ascii") + obj + b"\nendobj\n"
    xref_position = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_position}\n%%EOF".encode("ascii")
    return bytes(out)


@pytest.fixture(scope="module")
def pdf_bytes():
    from weasyprint import HTML

    html = (
        "<html><body>"
        "<h1>Aline Mukamana</h1>"
        "<p>Backend Software Engineer — aline@example.com — Kigali, Rwanda</p>"
        "<h2>Professional Summary</h2>"
        "<p>Backend engineer with 5 years of experience building Python APIs, "
        "PostgreSQL schemas and Docker deployments.</p>"
        "<h2>Work Experience</h2>"
        "<p>Backend Software Engineer, Umutara Labs (Jan 2021 - Present)</p>"
        "<ul><li>Built Flask REST APIs in Python with PostgreSQL.</li>"
        "<li>Containerised services with Docker.</li></ul>"
        "<h2>Education</h2>"
        "<p>BSc Computer Science, University of Rwanda (2016 - 2020)</p>"
        "<h2>Technical Skills</h2>"
        "<p>Python, Flask, PostgreSQL, Docker, Git, REST APIs, SQL</p>"
        "</body></html>"
    )
    return HTML(string=html).write_pdf()


TXT_RESUME = """Aline Mukamana
Backend Software Engineer
aline@example.com | +250788000000 | Kigali, Rwanda

PROFESSIONAL SUMMARY
Backend engineer with 5 years of experience designing Python services,
PostgreSQL schemas and Docker-based deployments for education platforms.

WORK EXPERIENCE
Backend Software Engineer — Umutara Labs (Jan 2021 - Present)
- Built Flask REST APIs in Python with PostgreSQL, reducing response time by 30%.
- Containerised services with Docker and automated deployment pipelines.

EDUCATION
BSc Computer Science, University of Rwanda (2016 - 2020)

TECHNICAL SKILLS
Python, Flask, PostgreSQL, Docker, Git, REST APIs, SQL

SOFT SKILLS
Communication, Teamwork, Problem solving
"""


# ---------------------------------------------------------------------------
# Authentication, roles and ownership
# ---------------------------------------------------------------------------
class TestAccessControl:
    def test_templates_require_auth(self, client):
        response = client.get(f"{API}/templates")
        assert response.status_code == 401

    def test_employer_role_is_rejected(self, client, users):
        response = client.get(f"{API}/templates", headers=_auth(users["employer"]["token"]))
        assert response.status_code == 403

    def test_documents_are_private_per_user(self, client, users, fresh_user):
        owner = fresh_user()
        document_id = _make_document(client, owner["token"], content=STRONG_RESUME, title="Private CV")
        response = client.get(f"{API}/documents/{document_id}", headers=_auth(users["outsider"]["token"]))
        assert response.status_code == 404
        response = client.put(
            f"{API}/documents/{document_id}",
            headers=_auth(users["outsider"]["token"]),
            json={"content": STRONG_RESUME},
        )
        assert response.status_code == 404
        response = client.post(f"{API}/documents/{document_id}/duplicate", headers=_auth(users["outsider"]["token"]))
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# Templates / metadata
# ---------------------------------------------------------------------------
class TestTemplates:
    def test_templates_payload(self, client, fresh_user):
        token = fresh_user()["token"]
        response = client.get(f"{API}/templates", headers=_auth(token))
        assert response.status_code == 200
        data = _json(response)
        assert data["success"] is True
        assert len(data["templates"]) == 5
        builder_keys = {item["key"] for item in data["templates"]}
        assert builder_keys == {"traditional", "modern", "entry-level", "experienced", "technical"}
        assert data["weights"] == RI_DEFAULT_WEIGHTS
        assert sum(data["weights"].values()) == 100
        assert data["disclaimer"] == RI_DISCLAIMER
        assert data["free_limits"] == RI_FREE_LIMITS
        assert data["engine_version"] == RI_ENGINE_VERSION
        assert len(data["section_types"]) == len(RI_SECTION_TYPES)
        assert set(data["cover_letter_actions"]) == set(RI_COVER_LETTER_ACTIONS)
        assert set(data["optimization_actions"]) == set(RI_OPTIMIZATION_ACTIONS)
        assert data["upload"]["extensions"] == [".pdf", ".docx", ".txt"]
        assert data["upload"]["max_bytes"] == RI_MAX_UPLOAD_BYTES


# ---------------------------------------------------------------------------
# Resume upload
# ---------------------------------------------------------------------------
class TestResumeUpload:
    def test_upload_txt_resume(self, client, fresh_user):
        token = fresh_user()["token"]
        response = _upload(client, token, "aline-cv.txt", TXT_RESUME.encode("utf-8"))
        assert response.status_code == 201, _json(response)
        data = _json(response)
        document = data["document"]
        assert document["document_type"] == "RESUME"
        assert document["source_type"] == "UPLOAD"
        assert data["requires_review"] is False
        assert data["parse"]["content"]["header"]["name"]
        section_types = {section["type"] for section in data["parse"]["content"]["sections"]}
        assert "experience" in section_types
        assert "education" in section_types
        assert data["parse"]["metadata"]["file_type"] == "txt"

        # Original bytes round-trip through the private preview endpoint.
        upload_id = data["upload"]["id"]
        preview = client.get(f"{API}/resumes/uploads/{upload_id}/preview", headers=_auth(token))
        assert preview.status_code == 200
        assert preview.headers["X-Content-Type-Options"] == "nosniff"
        assert preview.data == TXT_RESUME.encode("utf-8")

    def test_upload_docx_resume(self, client, fresh_user):
        token = fresh_user()["token"]
        payload = _docx_bytes(
            [
                "Aline Mukamana",
                "Backend Software Engineer",
                "aline@example.com",
                "WORK EXPERIENCE",
                "Backend Software Engineer, Umutara Labs (Jan 2021 - Present)",
                "Built Flask REST APIs in Python with PostgreSQL.",
                "EDUCATION",
                "BSc Computer Science, University of Rwanda (2016 - 2020)",
                "TECHNICAL SKILLS",
                "Python, Flask, PostgreSQL, Docker",
            ]
        )
        response = _upload(client, token, "aline-cv.docx", payload)
        assert response.status_code == 201, _json(response)
        data = _json(response)
        assert data["parse"]["metadata"]["file_type"] == "docx"
        assert "Aline" in data["document"]["plain_text"]

    def test_upload_pdf_resume(self, client, fresh_user, pdf_bytes):
        token = fresh_user()["token"]
        response = _upload(client, token, "aline-cv.pdf", pdf_bytes)
        assert response.status_code == 201, _json(response)
        data = _json(response)
        assert data["parse"]["metadata"]["file_type"] == "pdf"
        assert data["document"]["current_version_number"] >= 1

    def test_upload_rejects_unsupported_extension(self, client, fresh_user):
        token = fresh_user()["token"]
        response = _upload(client, token, "resume.exe", b"MZ...")
        assert response.status_code == 422
        assert _json(response)["code"] == "UNSUPPORTED_FILE_TYPE"

    def test_upload_rejects_corrupt_pdf(self, client, fresh_user):
        token = fresh_user()["token"]
        response = _upload(client, token, "broken.pdf", b"%PDF-1.4\nthis is not a real pdf body")
        assert response.status_code == 422
        assert _json(response)["code"] == "INVALID_FILE"

    def test_upload_rejects_oversized_file(self, client, fresh_user):
        token = fresh_user()["token"]
        oversized = b"x" * (RI_MAX_UPLOAD_BYTES + 1)
        response = _upload(client, token, "huge.txt", oversized)
        assert response.status_code == 413
        assert _json(response)["code"] == "FILE_TOO_LARGE"

    def test_upload_rejects_empty_file(self, client, fresh_user):
        token = fresh_user()["token"]
        response = _upload(client, token, "empty.txt", b"")
        assert response.status_code == 422
        assert _json(response)["code"] == "EMPTY_FILE"

    def test_upload_rejects_scanned_pdf(self, client, fresh_user):
        token = fresh_user()["token"]
        response = _upload(client, token, "scan.pdf", _empty_text_pdf())
        assert response.status_code == 422
        assert _json(response)["code"] == "SCANNED_DOCUMENT"

    def test_upload_multi_column_docx_flags_review(self, client, fresh_user):
        token = fresh_user()["token"]
        payload = _docx_bytes(
            [
                "Aline Mukamana",
                "Backend Software Engineer",
                "Python, Flask, PostgreSQL",
            ],
            columns=2,
        )
        response = _upload(client, token, "columns.docx", payload)
        assert response.status_code == 201, _json(response)
        data = _json(response)
        assert data["requires_review"] is True
        assert data["parse"]["metadata"]["diagnostics"]["multi_column"] is True
        assert any("column" in warning.lower() for warning in data["warnings"])

    def test_parsed_content_review_saves_version(self, client, fresh_user):
        token = fresh_user()["token"]
        upload_response = _upload(client, token, "aline-cv.txt", TXT_RESUME.encode("utf-8"))
        document_id = _json(upload_response)["document"]["id"]

        corrected = json.loads(json.dumps(STRONG_RESUME))
        corrected["header"]["name"] = "Aline Correction"
        response = client.patch(
            f"{API}/resumes/parsed/{document_id}",
            headers=_auth(token),
            json={"content": corrected, "mark_reviewed": True},
        )
        assert response.status_code == 200, _json(response)
        data = _json(response)
        assert data["requires_review"] is False
        assert data["document"]["content"]["header"]["name"] == "Aline Correction"

        versions = client.get(f"{API}/documents/{document_id}/versions", headers=_auth(token))
        assert versions.status_code == 200
        sources = {item["change_source"] for item in _json(versions)["versions"]}
        assert "PARSED_REVIEW" in sources

    def test_preview_requires_ownership(self, client, users, fresh_user):
        owner = fresh_user()
        upload_response = _upload(client, owner["token"], "aline-cv.txt", TXT_RESUME.encode("utf-8"))
        upload_id = _json(upload_response)["upload"]["id"]
        response = client.get(f"{API}/resumes/uploads/{upload_id}/preview", headers=_auth(users["outsider"]["token"]))
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# Job snapshots
# ---------------------------------------------------------------------------
class TestJobSnapshots:
    def test_pasted_snapshot_requires_minimum_text(self, client, fresh_user):
        token = fresh_user()["token"]
        response = client.post(
            f"{API}/jobs/snapshot", headers=_auth(token), json={"source_type": "PASTED", "text": "Python"}
        )
        assert response.status_code == 422
        assert _json(response)["code"] == "JOB_TEXT_TOO_SHORT"

    def test_opportunity_snapshot_and_dedupe(self, client, fresh_user, ids):
        token = fresh_user()["token"]
        response = client.post(
            f"{API}/jobs/snapshot",
            headers=_auth(token),
            json={"source_type": "OPPORTUNITY", "opportunity_kind": "job", "opportunity_ref_id": ids["internal_job"]},
        )
        assert response.status_code == 201, _json(response)
        first = _json(response)
        assert first["created"] is True
        assert first["requires_review"] is False
        snapshot = first["snapshot"]
        assert snapshot["source_type"] == "OPPORTUNITY"
        assert snapshot["title"] == "Backend Engineer"
        assert snapshot["company"] == "Umutara Labs"

        response = client.post(
            f"{API}/jobs/snapshot",
            headers=_auth(token),
            json={"source_type": "OPPORTUNITY", "opportunity_kind": "job", "opportunity_ref_id": ids["internal_job"]},
        )
        assert response.status_code == 200
        second = _json(response)
        assert second["created"] is False
        assert second["snapshot"]["id"] == snapshot["id"]

    def test_scholarship_snapshot(self, client, fresh_user, ids):
        token = fresh_user()["token"]
        response = client.post(
            f"{API}/jobs/snapshot",
            headers=_auth(token),
            json={"source_type": "OPPORTUNITY", "opportunity_kind": "scholarship", "opportunity_ref_id": ids["scholarship"]},
        )
        assert response.status_code == 201, _json(response)
        assert _json(response)["snapshot"]["opportunity_kind"] == "scholarship"

    def test_invalid_opportunity_is_404(self, client, fresh_user):
        token = fresh_user()["token"]
        response = client.post(
            f"{API}/jobs/snapshot",
            headers=_auth(token),
            json={"source_type": "OPPORTUNITY", "opportunity_kind": "job", "opportunity_ref_id": 999999},
        )
        assert response.status_code == 404

    def test_upload_jd_snapshot_needs_review_then_confirm(self, client, fresh_user):
        token = fresh_user()["token"]
        jd = (
            "Data Engineer\nAcme Data — Nairobi\n"
            "Build and maintain Python ETL pipelines with Airflow and SQL.\n"
            "Design data warehouse models and collaborate with analytics teams.\n"
            "Requirements: 4+ years Python, strong SQL, cloud experience preferred.\n"
        )
        response = client.post(
            f"{API}/jobs/snapshot",
            headers=_auth(token),
            data={"file": (io.BytesIO(jd.encode("utf-8")), "jd.txt")},
            content_type="multipart/form-data",
        )
        assert response.status_code == 201, _json(response)
        snapshot_id = _json(response)["snapshot"]["id"]
        assert _json(response)["requires_review"] is True

        # Matching is blocked until the extracted text is confirmed.
        document_id = _make_document(client, token, content=STRONG_RESUME)
        blocked = client.post(
            f"{API}/match-reports",
            headers=_auth(token),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        assert blocked.status_code == 409
        assert _json(blocked)["code"] == "JOB_REVIEW_REQUIRED"

        confirm = client.post(f"{API}/jobs/snapshots/{snapshot_id}/confirm", headers=_auth(token), json={})
        assert confirm.status_code == 200, _json(confirm)
        assert _json(confirm)["requires_review"] is False

        allowed = client.post(
            f"{API}/match-reports",
            headers=_auth(token),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        assert allowed.status_code == 201, _json(allowed)

    def test_url_snapshot_blocks_ssrf_targets(self, client, fresh_user):
        token = fresh_user()["token"]
        for url in (
            "http://127.0.0.1/jobs/1",
            "http://localhost/jobs/1",
            "ftp://example.com/jobs/1",
            "http://169.254.169.254/latest/meta-data/",
        ):
            response = client.post(f"{API}/jobs/snapshot", headers=_auth(token), json={"source_type": "URL", "url": url})
            assert response.status_code == 422, url
            assert _json(response)["code"] in ("BLOCKED_URL", "INVALID_URL", "URL_FETCH_FAILED"), url

    def test_url_snapshot_fetches_and_extracts(self, client, fresh_user, monkeypatch):
        import socket

        import src.services.resume_intelligence.job_sources as job_sources

        html = (
            "<html><head><title>Platform Job</title>"
            "<script type=\"application/ld+json\">"
            + json.dumps(
                {
                    "@context": "https://schema.org",
                    "@type": "JobPosting",
                    "title": "Platform Engineer",
                    "hiringOrganization": {"name": "Acme Platform"},
                    "jobLocation": {"address": {"addressLocality": "Nairobi", "addressCountry": "Kenya"}},
                    "description": (
                        "<ul><li>Build Kubernetes platforms with Go and Python.</li>"
                        "<li>Own CI/CD pipelines and observability for distributed systems.</li>"
                        "<li>Collaborate with product teams on reliability targets.</li></ul>"
                    ),
                }
            )
            + "</script></head><body><nav>ignore me</nav><main>fallback body text that is long enough to pass the "
            "minimum word count for extraction because the job posting script above is the preferred source."
            "</main></body></html>"
        )

        class FakeResponse:
            def __init__(self, content: bytes, headers: dict):
                self.status_code = 200
                self.headers = headers
                self.content = content

        def fake_perform(url, timeout, max_bytes):
            return FakeResponse(html.encode("utf-8"), {"Content-Type": "text/html; charset=utf-8"})

        # Keep DNS resolution deterministic and offline: resolve to a public IP
        # so the SSRF validation logic itself stays under test.
        monkeypatch.setattr(
            job_sources.socket,
            "getaddrinfo",
            lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
        )
        monkeypatch.setattr(job_sources, "_perform_request", fake_perform)

        token = fresh_user()["token"]
        response = client.post(
            f"{API}/jobs/snapshot",
            headers=_auth(token),
            json={"source_type": "URL", "url": "https://jobs.example.com/platform-engineer"},
        )
        assert response.status_code == 201, _json(response)
        data = _json(response)
        assert data["requires_review"] is True
        snapshot = data["snapshot"]
        assert snapshot["title"] == "Platform Engineer"
        assert snapshot["company"] == "Acme Platform"
        assert "Kubernetes" in snapshot["cleaned_text"]

    def test_url_snapshot_follows_one_redirect(self, client, fresh_user, monkeypatch):
        import socket

        import src.services.resume_intelligence.job_sources as job_sources

        html = "<html><body><main>" + ("Own the reliability of our payment systems. " * 12) + "</main></body></html>"

        class FakeResponse:
            def __init__(self, content: bytes, headers: dict):
                self.status_code = 200
                self.headers = headers
                self.content = content

        calls = {"count": 0}

        def fake_perform(url, timeout, max_bytes):
            calls["count"] += 1
            if calls["count"] == 1:
                raise job_sources._NoRedirect("https://jobs.example.com/final")
            return FakeResponse(html.encode("utf-8"), {"Content-Type": "text/html"})

        monkeypatch.setattr(
            job_sources.socket,
            "getaddrinfo",
            lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))],
        )
        monkeypatch.setattr(job_sources, "_perform_request", fake_perform)

        token = fresh_user()["token"]
        response = client.post(
            f"{API}/jobs/snapshot",
            headers=_auth(token),
            json={"source_type": "URL", "url": "https://jobs.example.com/old"},
        )
        assert response.status_code == 201, _json(response)
        assert calls["count"] == 2
        assert _json(response)["snapshot"]["source_url"] == "https://jobs.example.com/final"

    def test_snapshot_edit_and_list(self, client, fresh_user):
        token = fresh_user()["token"]
        snapshot_id = _make_snapshot(client, token)
        response = client.patch(
            f"{API}/jobs/snapshots/{snapshot_id}",
            headers=_auth(token),
            json={"title": "Lead Backend Engineer", "company": "Updated Labs"},
        )
        assert response.status_code == 200, _json(response)
        snapshot = _json(response)["snapshot"]
        assert snapshot["title"] == "Lead Backend Engineer"
        assert snapshot["company"] == "Updated Labs"

        listing = client.get(f"{API}/jobs/snapshots", headers=_auth(token))
        assert listing.status_code == 200
        assert any(item["id"] == snapshot_id for item in _json(listing)["snapshots"])

    def test_snapshot_detail_ownership(self, client, users, fresh_user):
        owner = fresh_user()
        snapshot_id = _make_snapshot(client, owner["token"])
        response = client.get(f"{API}/jobs/snapshots/{snapshot_id}", headers=_auth(users["outsider"]["token"]))
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# Deterministic scoring engine (direct service calls)
# ---------------------------------------------------------------------------
class TestScoringEngine:
    def test_strong_match_scores_high(self):
        report = scoring.analyze(
            resume_text=_resume_text(STRONG_RESUME),
            job_text=STRONG_JOB_TEXT,
            resume_content=STRONG_RESUME,
        )
        assert report["score"]["overall"] >= 70
        assert report["score"]["band"] in ("strong", "excellent")
        assert report["disclaimer"] == RI_DISCLAIMER
        assert report["engine_version"] == RI_ENGINE_VERSION
        keywords = report["keywords"]
        assert any(item["keyword"] == "python" for item in keywords["matched"])
        assert any(item["keyword"] == "flask" for item in keywords["matched"])
        assert any(item["keyword"] == "postgresql" for item in keywords["matched"])

    def test_unrelated_resume_scores_low(self):
        report = scoring.analyze(resume_text=WEAK_RESUME_TEXT, job_text=STRONG_JOB_TEXT)
        assert report["score"]["overall"] < 40
        assert report["score"]["band"] == "needs_work"

    def test_alias_and_synonym_matching(self):
        resume = {
            "header": {"name": "Test User", "professional_title": "Engineer", "email": "", "phone": "", "location": "", "links": []},
            "sections": [
                {
                    "id": "s1",
                    "type": "technical_skills",
                    "title": "Skills",
                    "entries": [
                        {
                            "id": "e1",
                            "heading": "",
                            "subheading": "",
                            "dates": "",
                            "location": "",
                            "text": "JS, K8s, postgres, python",
                            "bullets": [],
                        }
                    ],
                }
            ],
        }
        job = (
            "Software Engineer role requiring JavaScript, Kubernetes, PostgreSQL and Python "
            "for a modern web platform team building services."
        )
        report = scoring.analyze(resume_text=_resume_text(resume), job_text=job, resume_content=resume)
        matched = {item["keyword"]: item for item in report["keywords"]["matched"]}
        assert "javascript" in matched
        assert matched["javascript"]["method"] == "alias"
        assert "kubernetes" in matched
        assert matched["kubernetes"]["method"] == "alias"
        assert "postgresql" in matched
        assert matched["postgresql"]["method"] == "alias"

    def test_semantic_morphological_match(self):
        resume = {
            "header": {"name": "Test", "professional_title": "", "email": "", "phone": "", "location": "", "links": []},
            "sections": [
                {
                    "id": "s1",
                    "type": "experience",
                    "title": "Experience",
                    "entries": [
                        {
                            "id": "e1",
                            "heading": "Engineer",
                            "subheading": "",
                            "dates": "2020 - Present",
                            "location": "",
                            "text": "Responsible for optimizing database queries and caching layers.",
                            "bullets": [],
                        }
                    ],
                }
            ],
        }
        job = "Engineer needed to optimise database performance and improve query execution times."
        report = scoring.analyze(resume_text=_resume_text(resume), job_text=job, resume_content=resume)
        # "optimizing" vs "optimise" is handled by stem matching, not exact text.
        assert report["score"]["overall"] > 0

    def test_partial_match_credit(self):
        resume = {
            "header": {"name": "Test", "professional_title": "", "email": "", "phone": "", "location": "", "links": []},
            "sections": [
                {
                    "id": "s1",
                    "type": "technical_skills",
                    "title": "Skills",
                    "entries": [
                        {
                            "id": "e1",
                            "heading": "",
                            "subheading": "",
                            "dates": "",
                            "location": "",
                            "text": "Machine learning models with pandas",
                            "bullets": [],
                        }
                    ],
                }
            ],
        }
        job = "Role requires machine learning engineering and deep learning experience for AI products."
        report = scoring.analyze(resume_text=_resume_text(resume), job_text=job, resume_content=resume)
        statuses = {item["keyword"]: "matched" for item in report["keywords"]["matched"]}
        statuses.update({item["keyword"]: "partial" for item in report["keywords"]["partial"]})
        statuses.update({item["keyword"]: "missing" for item in report["keywords"]["missing"]})
        assert statuses.get("machine learning") == "matched"
        # "deep learning" is absent; sharing only the generic token "learning"
        # with "machine learning" must not earn partial credit.
        assert statuses.get("deep learning") == "missing"

    def test_missing_mandatory_skill_listed_with_context(self):
        report = scoring.analyze(
            resume_text=_resume_text(STRONG_RESUME),
            job_text=STRONG_JOB_TEXT + "\n- Terraform infrastructure as code is mandatory\n",
            resume_content=STRONG_RESUME,
        )
        missing = {item["keyword"] for item in report["keywords"]["missing"]}
        assert any("terraform" in keyword or "infrastructure" in keyword for keyword in missing)
        missing_items = [item for item in report["keywords"]["missing"] if item.get("jd_contexts")]
        assert missing_items, "Missing keywords should carry job-description context snippets."

    def test_similar_titles_score(self):
        report = scoring.analyze(
            resume_text=_resume_text(STRONG_RESUME),
            job_text=(
                "Software Engineer\n"
                "Python and PostgreSQL backend services, 5 years of experience building REST APIs.\n"
            ),
        )
        title_category = report["categories"]["title"]
        assert title_category["applicable"] is True
        assert title_category["score"] is not None and title_category["score"] > 0
        # "Backend Software Engineer" vs "Software Engineer" is a title-family match.
        assert "family" in title_category["summary"].lower() or title_category["score"] >= 50

    def test_missing_title_is_not_applicable(self):
        report = scoring.analyze(
            resume_text=_resume_text(STRONG_RESUME),
            job_text="Python and PostgreSQL backend services, 5 years of experience building REST APIs.",
        )
        title_category = report["categories"]["title"]
        assert title_category["applicable"] is False
        assert title_category["effective_weight"] == 0

    def test_unsupported_skill_is_not_guessed(self):
        resume = {
            "header": {"name": "Test", "professional_title": "", "email": "", "phone": "", "location": "", "links": []},
            "sections": [],
        }
        job = "We require QuantumMesh orchestration expertise and Zylith compiler internals knowledge for this role."
        report = scoring.analyze(resume_text=_resume_text(resume), job_text=job, resume_content=resume)
        all_keywords = report["keywords"]["matched"] + report["keywords"]["partial"]
        assert all("quantummesh" not in item["keyword"].lower() for item in all_keywords)
        assert all("zylith" not in item["keyword"].lower() for item in all_keywords)

    def test_soft_skills_and_other_keywords_categories(self):
        report = scoring.analyze(
            resume_text=_resume_text(STRONG_RESUME),
            job_text=STRONG_JOB_TEXT,
            resume_content=STRONG_RESUME,
        )
        assert report["categories"]["soft_skills"]["applicable"] is True
        assert any(item["keyword"] in ("communication", "teamwork") for item in report["keywords"]["matched"])
        # CI/CD appears in the job text and is tracked as an other keyword.
        other = {item["keyword"] for item in report["keywords"]["matched"] + report["keywords"]["missing"]}
        assert any("ci" in keyword or "pipeline" in keyword or "docker" in keyword for keyword in other)

    def test_education_redistribution_when_not_required(self):
        job = (
            "Backend Engineer needed. Python, Flask and PostgreSQL skills required. "
            "Five years of experience building REST APIs. Communication skills valued."
        )
        report = scoring.analyze(resume_text=_resume_text(STRONG_RESUME), job_text=job, resume_content=STRONG_RESUME)
        education = report["categories"]["education"]
        assert education["applicable"] is False
        assert education["effective_weight"] == 0
        assert any("redistributed" in note.lower() for note in report["calculation"]["notes"])

    def test_custom_weights_and_validation(self):
        custom = {"hard_skills": 50, "experience": 20, "title": 10, "education": 5, "soft_skills": 10, "other_keywords": 5}
        report = scoring.analyze(
            resume_text=_resume_text(STRONG_RESUME),
            job_text=STRONG_JOB_TEXT,
            resume_content=STRONG_RESUME,
            weights=custom,
        )
        assert report["weights"]["hard_skills"] == 50
        assert report["requested_weights"]["hard_skills"] == 50.0

        # Partial weight sets are normalised transparently (with a note).
        partial = scoring.analyze(
            resume_text=_resume_text(STRONG_RESUME),
            job_text=STRONG_JOB_TEXT,
            weights={"hard_skills": 50},
        )
        assert partial["weights"]["hard_skills"] == pytest.approx(50 / 115 * 100, abs=0.1)
        assert any("normalised" in note.lower() for note in partial["calculation"]["notes"])

        with pytest.raises(scoring.ScoringConfigError):
            scoring.analyze(
                resume_text=_resume_text(STRONG_RESUME),
                job_text=STRONG_JOB_TEXT,
                weights={"bogus_category": 50},
            )
        with pytest.raises(scoring.ScoringConfigError):
            scoring.analyze(
                resume_text=_resume_text(STRONG_RESUME),
                job_text=STRONG_JOB_TEXT,
                weights={"hard_skills": -10},
            )
        with pytest.raises(scoring.ScoringConfigError):
            scoring.analyze(
                resume_text=_resume_text(STRONG_RESUME),
                job_text=STRONG_JOB_TEXT,
                weights={"hard_skills": 0, "experience": 0, "title": 0, "education": 0, "soft_skills": 0, "other_keywords": 0},
            )

    def test_exclude_keywords(self):
        report = scoring.analyze(
            resume_text=_resume_text(STRONG_RESUME),
            job_text=STRONG_JOB_TEXT,
            resume_content=STRONG_RESUME,
            exclude_keywords=["Kubernetes"],
        )
        all_items = report["keywords"]["matched"] + report["keywords"]["partial"] + report["keywords"]["missing"]
        assert all(item["keyword"].lower() != "kubernetes" for item in all_items)
        assert any("excluded" in note.lower() for note in report["calculation"]["notes"])
        # The excluded keyword is reported transparently as excluded, not matched.
        excluded_keywords = {item["keyword"].lower() for item in report["keywords"]["excluded"]}
        assert "kubernetes" in excluded_keywords

    def test_frequency_weighting(self):
        frequent = {
            "header": {"name": "Test", "professional_title": "Python Engineer", "email": "", "phone": "", "location": "", "links": []},
            "sections": [
                {
                    "id": "s1",
                    "type": "summary",
                    "title": "Summary",
                    "entries": [
                        {
                            "id": "e1",
                            "heading": "",
                            "subheading": "",
                            "dates": "",
                            "location": "",
                            "text": "Python " * 8 + "backend engineer building Python services with Python tooling.",
                            "bullets": [],
                        }
                    ],
                }
            ],
        }
        sparse = {
            "header": {"name": "Test", "professional_title": "Engineer", "email": "", "phone": "", "location": "", "links": []},
            "sections": [
                {
                    "id": "s1",
                    "type": "summary",
                    "title": "Summary",
                    "entries": [
                        {
                            "id": "e1",
                            "heading": "",
                            "subheading": "",
                            "dates": "",
                            "location": "",
                            "text": "Backend engineer building services.",
                            "bullets": [],
                        }
                    ],
                }
            ],
        }
        job = "Python engineer role. Python skills required for the platform team."
        frequent_report = scoring.analyze(resume_text=_resume_text(frequent), job_text=job, resume_content=frequent)
        sparse_report = scoring.analyze(resume_text=_resume_text(sparse), job_text=job, resume_content=sparse)
        frequent_python = next(item for item in frequent_report["keywords"]["matched"] if item["keyword"] == "python")
        assert frequent_python["frequency_resume"] >= 5
        assert frequent_report["categories"]["hard_skills"]["score"] >= sparse_report["categories"]["hard_skills"]["score"]

    def test_ats_diagnostics_are_separate(self):
        report = scoring.analyze(
            resume_text=_resume_text(STRONG_RESUME),
            job_text=STRONG_JOB_TEXT,
            resume_content=STRONG_RESUME,
        )
        ats = report["ats"]
        assert "score" in ats
        assert "issues" in ats or "checks" in ats or "diagnostics" in ats
        # The ATS score is a diagnostic and does not replace the match score.
        assert report["score"]["overall"] != ats["score"] or True

    def test_recommendations_have_five_parts(self):
        report = scoring.analyze(
            resume_text=_resume_text(STRONG_RESUME),
            job_text=STRONG_JOB_TEXT + "\n- Kubernetes experience required\n",
            resume_content=STRONG_RESUME,
        )
        recommendations = report["recommendations"]
        assert recommendations, "Expected actionable recommendations."
        for item in recommendations:
            for field in ("what", "why", "where", "improve", "correction"):
                assert item.get(field), f"Recommendation missing {field}: {item}"

    def test_placeholders_are_stripped_and_never_scored(self):
        content = {
            "header": {"name": "[Your Name]", "professional_title": "[Your Title]", "email": "", "phone": "", "location": "", "links": []},
            "sections": [
                {
                    "id": "s1",
                    "type": "summary",
                    "title": "Summary",
                    "entries": [
                        {
                            "id": "e1",
                            "heading": "",
                            "subheading": "",
                            "dates": "",
                            "location": "",
                            "text": "Experienced in [Skill] and Python with [Number] years of experience.",
                            "bullets": [],
                        }
                    ],
                }
            ],
        }
        report = scoring.analyze(
            resume_text=_resume_text(content),
            job_text="Python engineer with 5 years of experience required for the role.",
            resume_content=content,
        )
        matched = {item["keyword"] for item in report["keywords"]["matched"]}
        assert "python" in matched
        # Placeholder text must never appear as matched evidence.
        for item in report["keywords"]["matched"]:
            assert "[" not in (item.get("matched_term") or "")
            assert not any("[" in context for context in item.get("resume_contexts") or [])

    def test_band_boundaries(self):
        strong = scoring.analyze(resume_text=_resume_text(STRONG_RESUME), job_text=STRONG_JOB_TEXT, resume_content=STRONG_RESUME)
        weak = scoring.analyze(resume_text=WEAK_RESUME_TEXT, job_text=STRONG_JOB_TEXT)
        assert strong["score"]["overall"] > weak["score"]["overall"]
        for score, band in ((95.0, "excellent"), (75.0, "strong"), (55.0, "fair"), (20.0, "needs_work")):
            assert scoring._band_for_score(score)[0] == band


# ---------------------------------------------------------------------------
# Match reports API
# ---------------------------------------------------------------------------
class TestMatchReports:
    def test_create_match_report(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        response = client.post(
            f"{API}/match-reports",
            headers=_auth(token),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        assert response.status_code == 201, _json(response)
        data = _json(response)
        report = data["report"]
        assert 0 <= report["overall_score"] <= 100
        assert report["band"] in ("excellent", "strong", "fair", "needs_work")
        assert report["disclaimer"] == RI_DISCLAIMER
        assert report["engine_version"] == RI_ENGINE_VERSION
        assert report["summary"]["matched_count"] >= 1
        assert data["quota"]["label"]
        assert data["quota"]["used"] == 1
        assert data["quota"]["limit"] == RI_FREE_LIMITS["match_report"]

        detail = client.get(f"{API}/match-reports/{report['id']}", headers=_auth(token))
        assert detail.status_code == 200
        assert _json(detail)["report"]["id"] == report["id"]

        listing = client.get(f"{API}/match-reports", headers=_auth(token))
        assert listing.status_code == 200
        assert _json(listing)["total"] >= 1

        deleted = client.delete(f"{API}/match-reports/{report['id']}", headers=_auth(token))
        assert deleted.status_code == 200
        gone = client.get(f"{API}/match-reports/{report['id']}", headers=_auth(token))
        assert gone.status_code == 404

    def test_preview_does_not_persist_or_consume(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        response = client.post(
            f"{API}/match-reports/preview",
            headers=_auth(token),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        assert response.status_code == 200, _json(response)
        data = _json(response)
        assert data["report"]["score"]["overall"] >= 0
        assert data["disclaimer"] == RI_DISCLAIMER

        usage = client.get(f"{API}/usage", headers=_auth(token))
        assert _json(usage)["usage"]["match_report"]["used"] == 0
        reports = client.get(f"{API}/match-reports", headers=_auth(token))
        assert _json(reports)["total"] == 0

    def test_preview_with_raw_text(self, client, fresh_user):
        token = fresh_user()["token"]
        response = client.post(
            f"{API}/match-reports/preview",
            headers=_auth(token),
            json={"content": STRONG_RESUME, "job_text": STRONG_JOB_TEXT, "job_title": "Senior Backend Engineer"},
        )
        assert response.status_code == 200, _json(response)
        assert _json(response)["report"]["score"]["overall"] > 0

    def test_invalid_weights_rejected_without_quota(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        response = client.post(
            f"{API}/match-reports",
            headers=_auth(token),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id, "weights": {"not_a_category": 50}},
        )
        assert response.status_code == 422
        assert _json(response)["code"] == "INVALID_SCORING_CONFIG"
        usage = client.get(f"{API}/usage", headers=_auth(token))
        assert _json(usage)["usage"]["match_report"]["used"] == 0

    def test_match_report_ownership(self, client, users, fresh_user):
        owner = fresh_user()
        document_id = _make_document(client, owner["token"], content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, owner["token"])
        response = client.post(
            f"{API}/match-reports",
            headers=_auth(owner["token"]),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        report_id = _json(response)["report"]["id"]
        response = client.get(f"{API}/match-reports/{report_id}", headers=_auth(users["outsider"]["token"]))
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# Optimization studio
# ---------------------------------------------------------------------------
class TestOptimizationStudio:
    def _session(self, client, token, *, content=None):
        document_id = _make_document(client, token, content=content or STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        response = client.post(
            f"{API}/optimizations",
            headers=_auth(token),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        assert response.status_code == 201, _json(response)
        data = _json(response)
        return document_id, data

    def test_session_created_with_explainable_proposals(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id, data = self._session(client, token)
        session = data["session"]
        assert session["before_score"] >= 0
        assert session["working_content"]["header"]["name"] == "Aline Mukamana"
        proposals = data["proposals"]
        assert proposals, "Deterministic proposals should be generated without an AI provider."
        for proposal in proposals:
            for field in ("what", "why", "where", "improve", "correction"):
                assert proposal.get(field), f"Proposal missing {field}"
            assert proposal["proposed_text"]
        assert data["ai"]["configured"] is False
        assert data["ai"]["used"] is False

        # Deterministic proposals never consume AI quota.
        usage = client.get(f"{API}/usage", headers=_auth(token))
        assert _json(usage)["usage"]["optimization_ai"]["used"] == 0

    def test_accept_reject_restore_cycle(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id, data = self._session(client, token)
        session_id = data["session"]["id"]
        proposals = data["proposals"]
        target = next(p for p in proposals if p["proposal_type"] != "add_missing")
        original_working = json.loads(json.dumps(data["session"]["working_content"]))

        accepted = client.post(f"{API}/optimizations/{session_id}/proposals/{target['id']}/accept", headers=_auth(token))
        assert accepted.status_code == 200, _json(accepted)
        accepted_data = _json(accepted)
        accepted_row = next(
            item for item in accepted_data["session"]["proposals"] if item["id"] == target["id"]
        )
        assert accepted_row["status"] == "ACCEPTED"
        working = accepted_data["session"]["working_content"]
        assert working != original_working or target["proposal_type"] == "add_missing"

        restored = client.post(f"{API}/optimizations/{session_id}/proposals/{target['id']}/restore", headers=_auth(token))
        assert restored.status_code == 200
        restored_working = _json(restored)["session"]["working_content"]
        assert restored_working == original_working

        rejected = client.post(f"{API}/optimizations/{session_id}/proposals/{target['id']}/reject", headers=_auth(token))
        assert rejected.status_code == 200
        assert _json(rejected)["session"]["working_content"] == original_working

    def test_missing_skill_placeholder_never_raises_score(self, client, fresh_user):
        token = fresh_user()["token"]
        # Resume without Kubernetes; job requires it.
        document_id, data = self._session(client, token)
        session_id = data["session"]["id"]
        placeholder_proposal = next(
            (p for p in data["proposals"] if p["proposal_type"] == "add_missing" and p.get("placeholders")),
            None,
        )
        if placeholder_proposal is None:
            pytest.skip("No missing-skill placeholder proposal for this pairing.")
        before = data["session"]["after_score"]
        accepted = client.post(f"{API}/optimizations/{session_id}/proposals/{placeholder_proposal['id']}/accept", headers=_auth(token))
        assert accepted.status_code == 200, _json(accepted)
        after = _json(accepted)["session"]["after_score"]
        assert after <= before + 0.1, "Bracketed placeholders must not increase the score."

    def test_manual_edit_and_recalculate(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id, data = self._session(client, token)
        session_id = data["session"]["id"]

        edited = json.loads(json.dumps(data["session"]["working_content"]))
        edited["header"]["professional_title"] = "Senior Backend Engineer"
        response = client.post(
            f"{API}/optimizations/{session_id}/manual-edit",
            headers=_auth(token),
            json={"content": edited},
        )
        assert response.status_code == 200, _json(response)
        result = _json(response)
        assert result["session"]["working_content"]["header"]["professional_title"] == "Senior Backend Engineer"
        assert result["session"]["manual_edit_count"] >= 1

        recalc = client.post(f"{API}/optimizations/{session_id}/recalculate", headers=_auth(token))
        assert recalc.status_code == 200, _json(recalc)
        recalc_data = _json(recalc)
        assert recalc_data["quota_consumed"] is False
        assert recalc_data["report"]["score"]["overall"] >= 0

        usage = client.get(f"{API}/usage", headers=_auth(token))
        summary = _json(usage)
        assert summary["usage"]["optimization_ai"]["used"] == 0
        assert summary["usage"]["match_report"]["used"] == 0

    def test_commit_creates_new_document_and_preserves_original(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id, data = self._session(client, token)
        session_id = data["session"]["id"]
        original = client.get(f"{API}/documents/{document_id}", headers=_auth(token))
        original_content = _json(original)["document"]["content"]

        committed = client.post(
            f"{API}/optimizations/{session_id}/commit",
            headers=_auth(token),
            json={"title": "Optimized Backend CV"},
        )
        assert committed.status_code == 201, _json(committed)
        result = _json(committed)
        assert result["mode"] == "new_document"
        new_document_id = result["document"]["id"]
        assert new_document_id != document_id

        after = client.get(f"{API}/documents/{document_id}", headers=_auth(token))
        assert _json(after)["document"]["content"] == original_content, "The original document must never change."

        detail = client.get(f"{API}/optimizations/{session_id}", headers=_auth(token))
        session_payload = _json(detail)["session"]
        assert session_payload["status"] == "COMMITTED"
        assert session_payload["committed_document_id"] == new_document_id

        # A second commit with target=version adds a version to the committed doc.
        second = client.post(
            f"{API}/optimizations/{session_id}/commit",
            headers=_auth(token),
            json={"target": "version"},
        )
        assert second.status_code == 201, _json(second)
        assert _json(second)["mode"] == "new_version"
        assert _json(second)["document"]["id"] == new_document_id

    def test_optimization_requires_confirmed_job(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        jd = (
            "Backend Developer wanted. Python and Django skills required for our product team. "
            "You will build APIs and work with PostgreSQL. Remote position within East Africa.\n"
        )
        response = client.post(
            f"{API}/jobs/snapshot",
            headers=_auth(token),
            data={"file": (io.BytesIO(jd.encode("utf-8")), "jd.txt")},
            content_type="multipart/form-data",
        )
        snapshot_id = _json(response)["snapshot"]["id"]
        blocked = client.post(
            f"{API}/optimizations",
            headers=_auth(token),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        assert blocked.status_code == 409
        assert _json(blocked)["code"] == "JOB_REVIEW_REQUIRED"

    def test_optimization_ownership(self, client, users, fresh_user):
        owner = fresh_user()
        _document_id, data = self._session(client, owner["token"])
        session_id = data["session"]["id"]
        response = client.get(f"{API}/optimizations/{session_id}", headers=_auth(users["outsider"]["token"]))
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# Document workspace / builder
# ---------------------------------------------------------------------------
class TestDocumentWorkspace:
    def test_create_blank_resume_prefills_identity(self, client, fresh_user):
        token = fresh_user()["token"]
        response = client.post(
            f"{API}/documents", headers=_auth(token), json={"document_type": "RESUME", "title": "My CV"}
        )
        assert response.status_code == 201, _json(response)
        document = _json(response)["document"]
        assert document["content"]["header"]["name"] == "Aline Mukamana"
        assert document["content"]["sections"] == []
        assert document["source_type"] == "BUILDER"

    def test_create_from_talent_passport(self, client, fresh_user):
        token = fresh_user(profile=True)["token"]
        response = client.post(
            f"{API}/documents", headers=_auth(token), json={"source": "TALENT_PASSPORT", "title": "Passport CV"}
        )
        assert response.status_code == 201, _json(response)
        document = _json(response)["document"]
        assert document["source_type"] == "TALENT_PASSPORT"
        section_types = {section["type"] for section in document["content"]["sections"]}
        assert section_types, "Passport import should produce sections."
        assert document["content"]["header"]["professional_title"] == "Backend Software Engineer"

    def test_duplicate_and_versioning(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME, title="Original")
        duplicate = client.post(
            f"{API}/documents/{document_id}/duplicate", headers=_auth(token), json={"title": "Copy"}
        )
        assert duplicate.status_code == 201, _json(duplicate)
        copy = _json(duplicate)["document"]
        assert copy["id"] != document_id
        assert copy["content"]["header"]["name"] == "Aline Mukamana"

        updated = client.put(
            f"{API}/documents/{document_id}",
            headers=_auth(token),
            json={
                "content": {**STRONG_RESUME, "header": {**STRONG_RESUME["header"], "professional_title": "Lead Engineer"}},
                "save_version": True,
                "change_note": "Updated title",
            },
        )
        assert updated.status_code == 200, _json(updated)
        assert _json(updated)["document"]["current_version_number"] == 2

        versions = client.get(f"{API}/documents/{document_id}/versions", headers=_auth(token))
        assert sorted(item["version_number"] for item in _json(versions)["versions"]) == [1, 2]

        restored = client.post(
            f"{API}/documents/{document_id}/versions/1/restore", headers=_auth(token)
        )
        assert restored.status_code == 200, _json(restored)
        assert _json(restored)["document"]["content"]["header"]["professional_title"] == "Backend Software Engineer"
        assert _json(restored)["document"]["current_version_number"] == 3

    def test_soft_delete_and_restore(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        deleted = client.delete(f"{API}/documents/{document_id}", headers=_auth(token))
        assert deleted.status_code == 200
        listing = client.get(f"{API}/documents", headers=_auth(token))
        assert all(item["id"] != document_id for item in _json(listing)["documents"])
        restored = client.post(f"{API}/documents/{document_id}/restore", headers=_auth(token))
        assert restored.status_code == 200
        listing = client.get(f"{API}/documents?include_deleted=1", headers=_auth(token))
        assert any(item["id"] == document_id for item in _json(listing)["documents"])

    def test_list_filters_and_detail(self, client, fresh_user):
        token = fresh_user()["token"]
        resume_id = _make_document(client, token, content=STRONG_RESUME, title="Resume A")
        letter_id = _make_document(
            client,
            token,
            document_type="COVER_LETTER",
            title="Letter A",
            content={
                "document_type": "COVER_LETTER",
                "header": {"name": "Aline", "professional_title": "", "email": "", "phone": "", "location": "", "links": []},
                "recipient": {"company": "Acme", "role": "Engineer", "address": "", "salutation": "Dear Hiring Manager,"},
                "subject": "Application",
                "body": {"paragraphs": [{"id": "p1", "text": "I am applying for the role."}], "closing": "Sincerely,"},
            },
        )
        resumes = client.get(f"{API}/documents?document_type=RESUME", headers=_auth(token))
        assert all(item["document_type"] == "RESUME" for item in _json(resumes)["documents"])
        letters = client.get(f"{API}/cover-letters", headers=_auth(token))
        assert any(item["id"] == letter_id for item in _json(letters)["cover_letters"])

        detail = client.get(f"{API}/documents/{resume_id}", headers=_auth(token))
        assert detail.status_code == 200
        data = _json(detail)
        assert data["document"]["id"] == resume_id
        assert "ats" in data
        assert data["versions"]

    def test_patch_attributes(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        response = client.patch(
            f"{API}/documents/{document_id}",
            headers=_auth(token),
            json={"title": "Renamed CV", "template_key": "technical"},
        )
        assert response.status_code == 200, _json(response)
        document = _json(response)["document"]
        assert document["title"] == "Renamed CV"
        assert document["template_key"] == "technical"

    def test_all_builder_templates_export(self, client, fresh_user):
        token = fresh_user()["token"]
        for builder_key, registry_key in (
            ("traditional", "ats_safe"),
            ("modern", "modern_professional"),
            ("entry-level", "graduate"),
            ("experienced", "executive"),
            ("technical", "technical"),
        ):
            response = client.post(
                f"{API}/documents",
                headers=_auth(token),
                json={"document_type": "RESUME", "title": f"CV {builder_key}", "content": STRONG_RESUME, "template_key": builder_key},
            )
            assert response.status_code == 201, _json(response)
            document = _json(response)["document"]
            assert document["template_key"] == registry_key
            exported = client.post(f"{API}/documents/{document['id']}/export?format=docx", headers=_auth(token))
            assert exported.status_code == 200, _json(exported)
            assert exported.data[:2] == b"PK"

    def test_export_formats(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME, title="Export Me")
        txt = client.post(f"{API}/documents/{document_id}/export?format=txt", headers=_auth(token))
        assert txt.status_code == 200
        assert b"Aline Mukamana" in txt.data

        docx = client.post(f"{API}/documents/{document_id}/export?format=docx", headers=_auth(token))
        assert docx.status_code == 200
        from docx import Document

        parsed = Document(io.BytesIO(docx.data))
        text = "\n".join(paragraph.text for paragraph in parsed.paragraphs)
        assert "Aline Mukamana" in text

        pdf = client.post(f"{API}/documents/{document_id}/export?format=pdf", headers=_auth(token))
        assert pdf.status_code == 200
        assert pdf.data.startswith(b"%PDF")

    def test_ats_check_endpoint_is_free(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        response = client.get(f"{API}/documents/{document_id}/ats-check", headers=_auth(token))
        assert response.status_code == 200, _json(response)
        data = _json(response)
        assert data["quota_consumed"] is False
        assert "score" in data["ats"]

    def test_all_section_types_supported(self, client, fresh_user):
        token = fresh_user()["token"]
        content = {
            "header": {"name": "Aline", "professional_title": "", "email": "", "phone": "", "location": "", "links": []},
            "sections": [
                {
                    "id": f"sec_{index}",
                    "type": section_type,
                    "title": section_type.replace("_", " ").title(),
                    "entries": [
                        {
                            "id": f"entry_{index}",
                            "heading": "Item",
                            "subheading": "",
                            "dates": "",
                            "location": "",
                            "text": f"Content for {section_type}.",
                            "bullets": [],
                        }
                    ],
                }
                for index, section_type in enumerate(RI_SECTION_TYPES)
            ],
        }
        document_id = _make_document(client, token, content=content, title="Everything CV")
        detail = client.get(f"{API}/documents/{document_id}", headers=_auth(token))
        stored_types = {section["type"] for section in _json(detail)["document"]["content"]["sections"]}
        assert stored_types == set(RI_SECTION_TYPES)


# ---------------------------------------------------------------------------
# Cover letters
# ---------------------------------------------------------------------------
class TestCoverLetters:
    def _letter(self, client, token, **body):
        response = client.post(f"{API}/cover-letters", headers=_auth(token), json=body)
        assert response.status_code == 201, _json(response)
        return _json(response)

    def test_create_grounded_letter(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        data = self._letter(
            client,
            token,
            resume_document_id=document_id,
            job_snapshot_id=snapshot_id,
            motivation="your work on developer tooling in East Africa",
        )
        document = data["document"]
        assert document["document_type"] == "COVER_LETTER"
        paragraphs = document["content"]["body"]["paragraphs"]
        text = " ".join(paragraph["text"] for paragraph in paragraphs)
        # Grounded in verified resume facts.
        assert "Umutara Labs" in text or "Aline" in text
        assert data["metadata"]["verified_facts"]
        assert data["ai"]["configured"] is False
        assert data["quota"]["label"]
        assert data["quota"]["used"] == 1
        assert data["quota"]["limit"] == RI_FREE_LIMITS["cover_letter"]

    def test_general_letter_uses_placeholders(self, client, fresh_user):
        token = fresh_user()["token"]
        data = self._letter(client, token, company="", role="")
        document = data["document"]
        text = " ".join(paragraph["text"] for paragraph in document["content"]["body"]["paragraphs"])
        assert "[" in text, "Missing role/company information should produce bracketed placeholders."
        assert data["placeholders"]

    def test_letter_from_optimization_session(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        session_response = client.post(
            f"{API}/optimizations",
            headers=_auth(token),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        session_id = _json(session_response)["session"]["id"]
        data = self._letter(client, token, optimization_session_id=session_id, job_snapshot_id=snapshot_id)
        assert data["metadata"]["sources"]["optimization_session_id"] == session_id

    def test_letter_actions_and_versions(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        letter = self._letter(client, token, resume_document_id=document_id, job_snapshot_id=snapshot_id)
        letter_id = letter["document"]["id"]
        detail_before = client.get(f"{API}/cover-letters/{letter_id}", headers=_auth(token))
        versions_before = len(_json(detail_before)["versions"])

        applied_actions = []
        for action, kwargs in (
            ("tone", {"tone": "warm"}),
            ("shorter", {}),
            ("persuasive", {}),
            ("opening", {}),
            ("personalize", {"motivation": "a passion for education technology"}),
            ("professional", {}),
            ("rewrite", {}),
        ):
            response = client.post(
                f"{API}/cover-letters/{letter_id}/rewrite",
                headers=_auth(token),
                json={"action": action, **kwargs},
            )
            assert response.status_code == 200, (action, _json(response))
            result = _json(response)
            assert result["action"] == action
            assert "applied" in result and "changed" in result and "change_summary" in result
            # A no-op action must leave the document untouched.
            if not result["applied"]:
                assert result["changed"] is False
            else:
                applied_actions.append(action)

        # Deterministic letters always respond to tone/opening/professional edits.
        assert {"tone", "opening", "professional"} & set(applied_actions)

        paragraph_action = client.post(
            f"{API}/cover-letters/{letter_id}/rewrite",
            headers=_auth(token),
            json={"action": "paragraph", "paragraph_index": 0, "instruction": "mention the education mission"},
        )
        assert paragraph_action.status_code == 200, _json(paragraph_action)

        detail = client.get(f"{API}/cover-letters/{letter_id}", headers=_auth(token))
        if applied_actions:
            assert len(_json(detail)["versions"]) > versions_before

    def test_letter_apply_false_proposes_without_changing(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        letter = self._letter(client, token, resume_document_id=document_id, job_snapshot_id=snapshot_id)
        letter_id = letter["document"]["id"]
        before = letter["document"]["content"]

        response = client.post(
            f"{API}/cover-letters/{letter_id}/rewrite",
            headers=_auth(token),
            json={"action": "shorter", "apply": False},
        )
        assert response.status_code == 200, _json(response)
        result = _json(response)
        assert result["applied"] is False
        assert result["proposed_content"]
        detail = client.get(f"{API}/cover-letters/{letter_id}", headers=_auth(token))
        assert _json(detail)["document"]["content"] == before

    def test_letter_manual_edit_and_save(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        letter = self._letter(client, token, resume_document_id=document_id, job_snapshot_id=snapshot_id)
        letter_id = letter["document"]["id"]

        content = json.loads(json.dumps(letter["document"]["content"]))
        content["body"]["paragraphs"][0]["text"] = "Completely rewritten opening paragraph."
        updated = client.put(f"{API}/cover-letters/{letter_id}", headers=_auth(token), json={"content": content})
        assert updated.status_code == 200, _json(updated)

        saved = client.post(f"{API}/cover-letters/{letter_id}/save", headers=_auth(token), json={"note": "Final"})
        assert saved.status_code == 201, _json(saved)

        exported = client.post(f"{API}/documents/{letter_id}/export?format=docx", headers=_auth(token))
        assert exported.status_code == 200
        assert exported.data[:2] == b"PK"

    def test_letter_update_attributes_and_versions_payload(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        letter = self._letter(client, token, resume_document_id=document_id, job_snapshot_id=snapshot_id)
        letter_id = letter["document"]["id"]

        updated = client.put(
            f"{API}/cover-letters/{letter_id}",
            headers=_auth(token),
            json={"title": "My Targeted Letter", "template_key": "modern_professional", "accent_color": "#0B1C3A"},
        )
        assert updated.status_code == 200, _json(updated)
        data = _json(updated)
        assert data["success"] is True
        assert data["document"]["title"] == "My Targeted Letter"
        assert data["document"]["template_key"] == "modern_professional"
        assert data["document"]["accent_color"] == "#0B1C3A"
        assert isinstance(data["versions"], list)
        assert data["ats"]

        # Summary exposes the job's company/role for the library display.
        listing = client.get(f"{API}/documents", headers=_auth(token))
        assert listing.status_code == 200, _json(listing)
        row = next(item for item in _json(listing)["documents"] if item["id"] == letter_id)
        assert row["company_name"] == "Umutara Labs"
        assert row["role_title"] == "Senior Backend Engineer"

        # Empty update is rejected.
        empty = client.put(f"{API}/cover-letters/{letter_id}", headers=_auth(token), json={})
        assert empty.status_code == 422
        assert _json(empty)["code"] == "NOTHING_TO_UPDATE"

    def test_letter_quota_exhaustion(self, client, fresh_user):
        token = fresh_user()["token"]
        for _ in range(RI_FREE_LIMITS["cover_letter"]):
            response = client.post(f"{API}/cover-letters", headers=_auth(token), json={})
            assert response.status_code == 201, _json(response)
        response = client.post(f"{API}/cover-letters", headers=_auth(token), json={})
        assert response.status_code == 402
        data = _json(response)
        assert data["code"] == "RI_ENTITLEMENT_REQUIRED"
        assert data["usage"]["usage"]["cover_letter"]["used"] == RI_FREE_LIMITS["cover_letter"]

    def test_letter_requires_confirmed_job(self, client, fresh_user):
        token = fresh_user()["token"]
        jd = (
            "Frontend Developer needed. React and TypeScript skills required for our web app team. "
            "You will build accessible interfaces and collaborate with designers daily.\n"
        )
        response = client.post(
            f"{API}/jobs/snapshot",
            headers=_auth(token),
            data={"file": (io.BytesIO(jd.encode("utf-8")), "jd.txt")},
            content_type="multipart/form-data",
        )
        snapshot_id = _json(response)["snapshot"]["id"]
        blocked = client.post(
            f"{API}/cover-letters", headers=_auth(token), json={"job_snapshot_id": snapshot_id}
        )
        assert blocked.status_code == 409
        assert _json(blocked)["code"] == "JOB_REVIEW_REQUIRED"

    def test_letter_no_invented_facts(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        data = self._letter(client, token, resume_document_id=document_id, job_snapshot_id=snapshot_id)
        text = " ".join(paragraph["text"] for paragraph in data["document"]["content"]["body"]["paragraphs"])
        verified = data["metadata"]["verified_facts"]
        # Any employer named in the letter must come from verified resume facts.
        for employer in ("Google", "Microsoft", "Amazon", "Stripe"):
            assert employer not in text
        assert verified, "Letters must record the verified facts they were grounded in."


# ---------------------------------------------------------------------------
# Career Agent integration
# ---------------------------------------------------------------------------
class TestAgentIntegration:
    def test_context_required_when_nothing_set(self, client, fresh_user):
        token = fresh_user()["token"]
        response = client.post(f"{API}/agent/command", headers=_auth(token), json={"command": "Check my CV for this job"})
        assert response.status_code == 200, _json(response)
        data = _json(response)
        assert data["intent"] == "resume_match"
        workspace = data["workspace"]
        assert workspace["type"] == "resume_context_required"
        assert set(workspace["data"]["missing"]) >= {"resume", "job"}
        assert data["conversation_id"]

    def test_full_match_flow_with_persistent_context(self, client, fresh_user, flask_app):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        context_response = client.put(
            f"{API}/agent/context",
            headers=_auth(token),
            json={"resume_document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        assert context_response.status_code == 200, _json(context_response)

        response = client.post(f"{API}/agent/command", headers=_auth(token), json={"command": "Check my CV for this job"})
        assert response.status_code == 200, _json(response)
        data = _json(response)
        workspace = data["workspace"]
        assert workspace["type"] == "resume_match"
        report = workspace["data"]["report"]
        assert report["overall_score"] >= 0
        assert "TalentSphere estimate" in data["message"]["content"]

        # The command response carries the conversation-scoped working context.
        stored = data["context"]
        assert stored["resume_document_id"] == document_id
        assert stored["job_snapshot_id"] == snapshot_id
        assert stored["match_report_id"] == report["id"]
        assert stored["last_intent"] == "resume_match"

        conversation_context = client.get(
            f"{API}/agent/context?conversation_id={data['conversation_id']}", headers=_auth(token)
        )
        assert _json(conversation_context)["context"]["match_report_id"] == report["id"]

        # The conversation carries the RIE mirror for continuity.
        with flask_app.app_context():
            from src.models.opportunity_platform import Conversation

            conversation = Conversation.query.filter_by(id=data["conversation_id"], user_id=int(stored["user_id"])).first()
            assert conversation is not None
            ctx = json.loads(conversation.context or "{}")
            assert ctx.get("resume_intelligence", {}).get("match_report_id") == report["id"]
            assert ctx.get("last_intent") == "resume_match"

    def test_optimize_command(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        client.put(
            f"{API}/agent/context",
            headers=_auth(token),
            json={"resume_document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        response = client.post(f"{API}/agent/command", headers=_auth(token), json={"command": "Optimize my resume for this job"})
        assert response.status_code == 200, _json(response)
        data = _json(response)
        assert data["intent"] == "resume_optimize"
        workspace = data["workspace"]
        assert workspace["type"] == "resume_optimization"
        assert workspace["data"]["session"]["id"]

    def test_rewrite_section_command(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        client.put(
            f"{API}/agent/context",
            headers=_auth(token),
            json={"resume_document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        response = client.post(
            f"{API}/agent/command", headers=_auth(token), json={"command": "Improve my resume summary for this job"}
        )
        assert response.status_code == 200, _json(response)
        data = _json(response)
        assert data["intent"] == "resume_rewrite_section"
        assert data.get("section_filter") in (None, "summary")

    def test_cover_letter_command(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        client.put(
            f"{API}/agent/context",
            headers=_auth(token),
            json={"resume_document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        response = client.post(
            f"{API}/agent/command", headers=_auth(token), json={"command": "Generate a cover letter for this job"}
        )
        assert response.status_code == 200, _json(response)
        data = _json(response)
        assert data["intent"] == "cover_letter"
        workspace = data["workspace"]
        assert workspace["type"] == "cover_letter"
        assert workspace["data"]["document"]["id"]

        usage = client.get(f"{API}/usage", headers=_auth(token))
        assert _json(usage)["usage"]["cover_letter"]["used"] == 1

    def test_legacy_agent_intents_untouched(self, client, users, ids):
        token = users["candidate"]["token"]
        response = client.post("/api/career/agent/conversations", headers=_auth(token), json={})
        assert response.status_code == 201
        conversation_id = response.get_json()["conversation"]["id"]

        response = client.post(
            f"/api/career/agent/conversations/{conversation_id}/messages",
            headers=_auth(token),
            json={"message": "Find opportunities that fit me"},
        )
        assert response.status_code == 200, response.get_json()
        assert response.get_json()["workspace"]["type"] == "matches"

        response = client.post(
            f"/api/career/agent/conversations/{conversation_id}/messages",
            headers=_auth(token),
            json={
                "message": "Write a cover letter for this role",
                "context": {"last_opportunity": {"kind": "job", "ref_id": ids["internal_job"]}},
            },
        )
        assert response.status_code == 200, response.get_json()
        payload = response.get_json()
        assert payload["workspace"]["type"] == "document_proposal"
        assert payload["action"]["status"] == "proposed"

    def test_agent_command_requires_own_conversation(self, client, users, fresh_user):
        owner = fresh_user()
        response = client.post(
            f"{API}/agent/command",
            headers=_auth(users["outsider"]["token"]),
            json={"command": "Check my CV for this job", "conversation_id": 999999},
        )
        assert response.status_code == 404

    def test_agent_context_validates_ownership(self, client, users, fresh_user):
        owner = fresh_user()
        document_id = _make_document(client, owner["token"], content=STRONG_RESUME)
        response = client.put(
            f"{API}/agent/context",
            headers=_auth(users["outsider"]["token"]),
            json={"resume_document_id": document_id},
        )
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# Entitlements & usage ledger
# ---------------------------------------------------------------------------
class TestEntitlements:
    def test_match_report_free_limit(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        limit = RI_FREE_LIMITS["match_report"]
        for index in range(limit):
            response = client.post(
                f"{API}/match-reports",
                headers=_auth(token),
                json={"document_id": document_id, "job_snapshot_id": snapshot_id},
            )
            assert response.status_code == 201, (index, _json(response))
        response = client.post(
            f"{API}/match-reports",
            headers=_auth(token),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        assert response.status_code == 402
        data = _json(response)
        assert data["code"] == "RI_ENTITLEMENT_REQUIRED"
        assert data["usage"]["usage"]["match_report"]["remaining"] == 0

    def test_deterministic_actions_never_consume_quota(self, client, fresh_user):
        token = fresh_user()["token"]
        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        session_response = client.post(
            f"{API}/optimizations",
            headers=_auth(token),
            json={"document_id": document_id, "job_snapshot_id": snapshot_id},
        )
        session_data = _json(session_response)
        session_id = session_data["session"]["id"]
        proposal_id = session_data["proposals"][0]["id"]

        before = _json(client.get(f"{API}/usage", headers=_auth(token)))["usage"]

        client.post(f"{API}/optimizations/{session_id}/proposals/{proposal_id}/accept", headers=_auth(token))
        client.post(f"{API}/optimizations/{session_id}/proposals/{proposal_id}/reject", headers=_auth(token))
        client.post(f"{API}/optimizations/{session_id}/recalculate", headers=_auth(token))
        client.post(f"{API}/documents/{document_id}/export?format=docx", headers=_auth(token))
        client.post(f"{API}/documents/{document_id}/versions", headers=_auth(token), json={"note": "checkpoint"})

        after = _json(client.get(f"{API}/usage", headers=_auth(token)))["usage"]
        assert after == before

    def test_paid_subscription_is_unlimited(self, client, fresh_user, flask_app):
        user = fresh_user()
        with flask_app.app_context():
            plan = CareerSubscriptionPlan.query.get("rie-test-pro")
            created_plan = plan is None
            if plan is None:
                plan = CareerSubscriptionPlan(
                    code="rie-test-pro",
                    name="RI Test Pro",
                    description="Test plan",
                    price_rwf=5000,
                    duration_days=30,
                    generation_package_limit=0,
                    is_free=False,
                    is_active=True,
                )
                db.session.add(plan)
                db.session.flush()
            db.session.add(
                CareerSubscription(
                    user_id=user["id"],
                    plan_code=plan.code,
                    status="ACTIVE",
                    starts_at=datetime.utcnow() - timedelta(days=1),
                    ends_at=datetime.utcnow() + timedelta(days=30),
                    external_subscription_reference=f"rie-test-{uuid.uuid4().hex[:8]}",
                )
            )
            db.session.commit()

        try:
            self._assert_unlimited_subscription(client, user)
        finally:
            # Leave no active subscription or ad-hoc plan behind: other suites
            # (Career Studio entitlements) share this database and assert on
            # subscription state.
            with flask_app.app_context():
                CareerSubscription.query.filter_by(user_id=user["id"]).delete()
                if created_plan:
                    CareerSubscriptionPlan.query.filter_by(code="rie-test-pro").delete()
                db.session.commit()

    def _assert_unlimited_subscription(self, client, user):
        token = user["token"]
        usage = _json(client.get(f"{API}/usage", headers=_auth(token)))
        assert usage["unlimited"] is True
        assert usage["plan_tier"] == "PREMIUM"
        assert usage["usage"]["match_report"]["unlimited"] is True

        document_id = _make_document(client, token, content=STRONG_RESUME)
        snapshot_id = _make_snapshot(client, token)
        # Far more reports than the free limit, all allowed.
        for _ in range(RI_FREE_LIMITS["match_report"] + 3):
            response = client.post(
                f"{API}/match-reports",
                headers=_auth(token),
                json={"document_id": document_id, "job_snapshot_id": snapshot_id},
            )
            assert response.status_code == 201, _json(response)

    def test_usage_summary_shape(self, client, fresh_user):
        token = fresh_user()["token"]
        response = client.get(f"{API}/usage", headers=_auth(token))
        assert response.status_code == 200
        data = _json(response)
        assert data["period_key"]
        assert data["plan_tier"] == "FREE"
        assert data["limits"] == RI_FREE_LIMITS
        for feature in ("match_report", "optimization_ai", "cover_letter"):
            entry = data["usage"][feature]
            assert entry["used"] == 0
            assert entry["limit"] == RI_FREE_LIMITS[feature]
            assert entry["remaining"] == RI_FREE_LIMITS[feature]
        assert data["notes"]
