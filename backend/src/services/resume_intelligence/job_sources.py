"""Job target acquisition for Resume Intelligence.

Sources: existing TalentSphere opportunities (Job / Scholarship), pasted text,
uploaded JD files (PDF/DOCX/TXT) and external URLs (SSRF-safe fetch).
"""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
import ipaddress
import json
from pathlib import Path
import re
import socket
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

from src.config.resume_intelligence import RI_MAX_JOB_URL_BYTES

from .text import clean_inline, strip_html, word_count


class JobSourceError(RuntimeError):
    def __init__(self, message: str, *, code: str = "JOB_SOURCE_ERROR", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


# ---------------------------------------------------------------------------
# TalentSphere opportunities
# ---------------------------------------------------------------------------
def _json_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if not value:
        return []
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError):
        return [part.strip() for part in str(value).split(",") if part.strip()]
    if isinstance(parsed, list):
        return [str(item).strip() for item in parsed if str(item).strip()]
    return []


def build_opportunity_snapshot(kind: str, ref_id: int) -> Dict[str, Any]:
    """Read a published opportunity and normalise it into a job source."""
    from src.models.company import Company
    from src.models.job import Job
    from src.models.scholarship import Scholarship

    kind_clean = str(kind or "").strip().upper()
    try:
        ref_id = int(ref_id)
    except (TypeError, ValueError):
        raise JobSourceError("Opportunity id must be a number.", code="INVALID_OPPORTUNITY", status=400)

    if kind_clean in ("JOB", "OPPORTUNITY"):
        job = Job.query.filter_by(id=ref_id).first()
        if not job or job.status != "published":
            raise JobSourceError("Opportunity not found or not published.", code="OPPORTUNITY_NOT_FOUND", status=404)
        company_name = job.external_company_name or ""
        if not company_name and job.company_id:
            company = Company.query.filter_by(id=job.company_id).first()
            company_name = company.name if company else ""
        location = ", ".join(part for part in (job.city, job.state, job.country) if part)
        if job.is_remote or str(job.location_type or "").lower() == "remote":
            location = (location + " · Remote") if location else "Remote"
        required = _json_list(job.required_skills)
        preferred = _json_list(job.preferred_skills)
        pieces: List[str] = [f"Job title: {job.title}"]
        if company_name:
            pieces.append(f"Company: {company_name}")
        if location:
            pieces.append(f"Location: {location}")
        if job.employment_type:
            pieces.append(f"Employment type: {job.employment_type}")
        if job.experience_level:
            pieces.append(f"Experience level: {job.experience_level}")
        if job.education_requirement:
            pieces.append(f"Education requirement: {job.education_requirement}")
        if job.years_experience_min:
            pieces.append(f"Minimum experience: {job.years_experience_min} years")
        if required:
            pieces.append("Required skills: " + ", ".join(required))
        if preferred:
            pieces.append("Preferred skills: " + ", ".join(preferred))
        if job.summary:
            pieces.append("Summary: " + str(job.summary))
        if job.description:
            pieces.append("Description:\n" + strip_html(str(job.description)).strip())
        raw_text = "\n".join(piece for piece in pieces if piece).strip()
        return {
            "source_type": "OPPORTUNITY",
            "opportunity_kind": "job",
            "opportunity_ref_id": job.id,
            "title": clean_inline(job.title, max_length=400),
            "company": clean_inline(company_name, max_length=300),
            "location": clean_inline(location, max_length=255),
            "source_url": job.source_url or job.application_url,
            "raw_text": raw_text,
            "requires_review": False,
            "metadata": {
                "platform_job_id": job.id,
                "opportunity_type": job.opportunity_type,
                "employment_type": job.employment_type,
                "opportunity_title": job.title,
            },
        }

    if kind_clean == "SCHOLARSHIP":
        scholarship = Scholarship.query.filter_by(id=ref_id).first()
        if not scholarship or scholarship.status != "published":
            raise JobSourceError("Opportunity not found or not published.", code="OPPORTUNITY_NOT_FOUND", status=404)
        org_name = scholarship.external_organization_name or ""
        if not org_name and scholarship.organization_id:
            company = Company.query.filter_by(id=scholarship.organization_id).first()
            org_name = company.name if company else ""
        location = ", ".join(part for part in (scholarship.city, scholarship.state, scholarship.country) if part)
        pieces = [f"Opportunity title: {scholarship.title}"]
        if org_name:
            pieces.append(f"Organisation: {org_name}")
        if location:
            pieces.append(f"Location: {location}")
        if scholarship.study_level:
            pieces.append(f"Study level: {scholarship.study_level}")
        if scholarship.field_of_study:
            pieces.append(f"Field of study: {scholarship.field_of_study}")
        if scholarship.summary:
            pieces.append("Summary: " + str(scholarship.summary))
        if scholarship.description:
            pieces.append("Description:\n" + strip_html(str(scholarship.description)).strip())
        if scholarship.other_requirements:
            pieces.append("Requirements:\n" + str(scholarship.other_requirements).strip())
        raw_text = "\n".join(piece for piece in pieces if piece).strip()
        return {
            "source_type": "OPPORTUNITY",
            "opportunity_kind": "scholarship",
            "opportunity_ref_id": scholarship.id,
            "title": clean_inline(scholarship.title, max_length=400),
            "company": clean_inline(org_name, max_length=300),
            "location": clean_inline(location, max_length=255),
            "source_url": scholarship.source_url or scholarship.application_url,
            "raw_text": raw_text,
            "requires_review": False,
            "metadata": {
                "platform_scholarship_id": scholarship.id,
                "opportunity_type": "scholarship",
                "opportunity_title": scholarship.title,
            },
        }

    raise JobSourceError("Unknown opportunity kind.", code="INVALID_OPPORTUNITY", status=400)


# ---------------------------------------------------------------------------
# URL fetching (SSRF-safe)
# ---------------------------------------------------------------------------
_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "metadata.google.internal", "metadata"}


def validate_public_url(url: str) -> str:
    """Validate scheme, host and every resolved IP before any request is made."""
    raw = (url or "").strip()
    if not raw:
        raise JobSourceError("Enter a job posting URL.", code="INVALID_URL", status=422)
    if len(raw) > 2000:
        raise JobSourceError("The URL is too long.", code="INVALID_URL", status=422)
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise JobSourceError("Only http and https URLs are supported.", code="BLOCKED_URL", status=422)
    hostname = parsed.hostname
    if not hostname:
        raise JobSourceError("The URL is missing a hostname.", code="INVALID_URL", status=422)
    try:
        # Accessing .port validates the port range.
        port = parsed.port
    except ValueError:
        raise JobSourceError("The URL has an invalid port.", code="INVALID_URL", status=422)
    if port is not None and port not in (80, 443, 8080, 8443):
        raise JobSourceError("This URL uses an unsupported port.", code="BLOCKED_URL", status=422)
    lowered = hostname.lower().rstrip(".")
    if lowered in _BLOCKED_HOSTNAMES or lowered.endswith(".localhost") or lowered.endswith(".local") or lowered.endswith(".internal"):
        raise JobSourceError("This URL points to a private or internal address and cannot be fetched.", code="BLOCKED_URL", status=422)

    def _check_ip(ip_text: str) -> None:
        try:
            ip = ipaddress.ip_address(ip_text)
        except ValueError:
            raise JobSourceError("The URL host could not be resolved safely.", code="BLOCKED_URL", status=422)
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if (
            ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
            or ip.is_unspecified or not ip.is_global
        ):
            raise JobSourceError("This URL points to a private or internal address and cannot be fetched.", code="BLOCKED_URL", status=422)

    try:
        ipaddress.ip_address(lowered.split("%")[0])
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False
    if is_ip_literal:
        _check_ip(lowered.split("%")[0])
        return raw

    try:
        infos = socket.getaddrinfo(hostname, port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise JobSourceError("The URL hostname could not be resolved.", code="URL_FETCH_FAILED", status=422)
    if not infos:
        raise JobSourceError("The URL hostname could not be resolved.", code="URL_FETCH_FAILED", status=422)
    for info in infos:
        sockaddr = info[4]
        _check_ip(str(sockaddr[0]))
    return raw


class _FetchResponse:
    def __init__(self, status_code: int, headers: dict, content: bytes, url: str):
        self.status_code = status_code
        self.headers = headers
        self.content = content
        self.url = url


class _NoRedirect(Exception):
    def __init__(self, location: str):
        self.location = location


def _perform_request(url: str, timeout: Tuple[float, float], max_bytes: int) -> _FetchResponse:
    """Single HTTP GET without redirects, streaming with a hard byte cap."""
    import requests

    headers = {
        "User-Agent": "TalentSphere-ResumeIntelligence/1.0 (+job-description-reader)",
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
        "Accept-Language": "en-US,en;q=0.8",
    }
    try:
        response = requests.get(url, headers=headers, timeout=timeout, allow_redirects=False, stream=True)
    except requests.Timeout:
        raise JobSourceError("The job page took too long to respond.", code="URL_TIMEOUT", status=422)
    except requests.RequestException:
        raise JobSourceError("The job page could not be fetched.", code="URL_FETCH_FAILED", status=422)
    try:
        status = int(response.status_code)
        if status in (301, 302, 303, 307, 308):
            location = response.headers.get("Location")
            if not location:
                raise JobSourceError("The job page returned an invalid redirect.", code="URL_FETCH_FAILED", status=422)
            raise _NoRedirect(urljoin(url, location))
        if status >= 400:
            raise JobSourceError(f"The job page returned HTTP {status}.", code="URL_FETCH_FAILED", status=422)
        content_type = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type and content_type not in ("text/html", "application/xhtml+xml", "text/plain"):
            raise JobSourceError("The URL does not point to an HTML or text job page.", code="UNSUPPORTED_URL_CONTENT", status=422)
        payload = bytearray()
        for chunk in response.iter_content(chunk_size=16384):
            if not chunk:
                continue
            payload.extend(chunk)
            if len(payload) > max_bytes:
                raise JobSourceError("The job page is too large to process (over 2 MB).", code="URL_TOO_LARGE", status=422)
        return _FetchResponse(status, dict(response.headers), bytes(payload), url)
    finally:
        try:
            response.close()
        except Exception:
            pass


def _decode_bytes(payload: bytes, headers: dict) -> str:
    content_type = str(headers.get("Content-Type") or "")
    charset_match = re.search(r"charset=([A-Za-z0-9_\-]+)", content_type, re.I)
    candidates = []
    if charset_match:
        candidates.append(charset_match.group(1))
    meta_match = re.search(rb'charset=["\']?([A-Za-z0-9_\-]+)', payload[:4096], re.I)
    if meta_match:
        candidates.append(meta_match.group(1).decode("ascii", "ignore"))
    candidates.extend(["utf-8", "windows-1252", "latin-1"])
    for encoding in candidates:
        try:
            return payload.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return payload.decode("utf-8", errors="ignore")


def _iter_json_ld_objects(data: Any):
    if isinstance(data, list):
        for item in data:
            yield from _iter_json_ld_objects(item)
    elif isinstance(data, dict):
        yield data
        graph = data.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                yield from _iter_json_ld_objects(item)


def _is_job_posting(obj: dict) -> bool:
    raw_type = obj.get("@type")
    types = raw_type if isinstance(raw_type, list) else [raw_type]
    return any(str(item).lower() == "jobposting" for item in types if item)


def _job_posting_location(obj: dict) -> str:
    location = obj.get("jobLocation")
    entries = location if isinstance(location, list) else [location] if isinstance(location, dict) else []
    parts: List[str] = []
    for entry in entries[:2]:
        if not isinstance(entry, dict):
            continue
        address = entry.get("address")
        if isinstance(address, dict):
            for key in ("addressLocality", "addressRegion", "addressCountry"):
                value = address.get(key)
                if isinstance(value, dict):
                    value = value.get("name")
                if value and str(value).strip():
                    parts.append(str(value).strip())
            break
    return ", ".join(dict.fromkeys(parts))


def extract_job_text_from_html(html: str) -> Dict[str, Any]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html or "", "html.parser")
    page_title = clean_inline(soup.title.get_text(" ") if soup.title else "", max_length=300)
    meta = soup.find("meta", attrs={"property": "og:title"})
    title = clean_inline((meta.get("content") if meta else "") or page_title, max_length=300)

    job_posting: Optional[dict] = None
    for script in soup.find_all("script", attrs={"type": re.compile(r"application/ld\+json", re.I)}):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        try:
            parsed = json.loads(raw.strip())
        except (TypeError, ValueError):
            continue
        for obj in _iter_json_ld_objects(parsed):
            if _is_job_posting(obj):
                job_posting = obj
                break
        if job_posting:
            break

    company = ""
    location = ""
    description_html = ""
    if job_posting:
        title = clean_inline(job_posting.get("title") or title, max_length=300)
        org = job_posting.get("hiringOrganization")
        if isinstance(org, dict):
            company = clean_inline(org.get("name"), max_length=200)
        elif isinstance(org, str):
            company = clean_inline(org, max_length=200)
        location = clean_inline(_job_posting_location(job_posting), max_length=200)
        if isinstance(job_posting.get("description"), str):
            description_html = job_posting["description"]
        elif isinstance(job_posting.get("description"), list):
            description_html = " ".join(str(item) for item in job_posting["description"])

    # Remove noise from the page.
    for tag in soup(["script", "style", "noscript", "svg", "canvas", "iframe", "form", "nav", "header", "footer", "aside"]):
        tag.decompose()

    if description_html:
        body_text = strip_html(description_html)
    else:
        main = soup.find("article") or soup.find("main")
        if main is None:
            main = soup.find(attrs={"class": re.compile(r"(job|posting|description|content)", re.I)})
        if main is None:
            main = soup.body or soup
        body_text = main.get_text("\n")

    # Normalise whitespace while preserving paragraph breaks.
    lines = [re.sub(r"[ \t\f\v]+", " ", line).strip() for line in body_text.splitlines()]
    lines = [line for line in lines if line]
    cleaned = "\n".join(lines)
    # Drop obvious cookie/navigation noise lines at the start/end.
    node_re = re.compile(r"^(accept (all )?cookies|cookie (settings|policy)|we use cookies|skip to (main )?content|sign in|log in|menu|share this job).*$", re.I)
    lines = [line for line in lines if not node_re.match(line)]
    cleaned = "\n".join(lines)
    if len(cleaned) > 60000:
        cleaned = cleaned[:60000].rsplit("\n", 1)[0]
    return {
        "title": title or "",
        "company": company,
        "location": location,
        "text": cleaned,
    }


def fetch_job_url(url: str) -> Dict[str, Any]:
    """Fetch an external job posting with SSRF protection and text extraction."""
    current_url = validate_public_url(url)
    warnings: List[str] = []
    for _hop in range(4):
        try:
            response = _perform_request(current_url, (4.0, 8.0), RI_MAX_JOB_URL_BYTES)
            break
        except _NoRedirect as redirect:
            current_url = validate_public_url(redirect.location)
        else:  # pragma: no cover - loop always breaks or raises
            raise JobSourceError("The job page could not be fetched.", code="URL_FETCH_FAILED", status=422)
    else:
        raise JobSourceError("The job page redirected too many times.", code="URL_FETCH_FAILED", status=422)

    charset_header = response.headers.get("Content-Type", "")
    decoded = _decode_bytes(response.content, response.headers)
    if "html" in charset_header.lower() or re.search(r"<html|<body|<article|<main", decoded[:4000], re.I):
        extracted = extract_job_text_from_html(decoded)
    else:
        extracted = {"title": "", "company": "", "location": "", "text": decoded.strip()}

    text = extracted["text"].strip()
    if not text or word_count(text) < 20:
        raise JobSourceError(
            "Could not extract enough job description text from that page. Paste the job description instead.",
            code="URL_NO_CONTENT",
            status=422,
        )
    warnings.append("Text was extracted automatically from the URL. Review it before running the match analysis.")
    return {
        "raw_text": text,
        "title": extracted["title"],
        "company": extracted["company"],
        "location": extracted["location"],
        "source_url": current_url,
        "requires_review": True,
        "warnings": warnings,
        "extraction_method": "url_html",
    }


# ---------------------------------------------------------------------------
# Uploaded JD files
# ---------------------------------------------------------------------------
def extract_job_text_from_upload(filename: str, payload: bytes) -> Dict[str, Any]:
    from src.services.career_agent.document_extraction import (
        CareerDocumentExtractionError,
        CareerExtractionService,
        UnsupportedCareerDocument,
    )

    extension = Path(filename or "").suffix.lower()
    if extension not in (".pdf", ".docx", ".txt"):
        raise JobSourceError("Unsupported file type. Upload the job description as PDF, DOCX or TXT.", code="UNSUPPORTED_FILE_TYPE", status=422)
    extractor = CareerExtractionService()
    try:
        result = extractor.extract_upload(filename=filename, payload=payload, allow_image_analysis=False)
    except UnsupportedCareerDocument as exc:
        message = str(exc)
        code = "FILE_TOO_LARGE" if "10 MB" in message else ("EMPTY_FILE" if "empty" in message.lower() else "INVALID_FILE")
        raise JobSourceError(message, code=code, status=422) from exc
    except CareerDocumentExtractionError as exc:
        lowered = str(exc).lower()
        code = "SCANNED_DOCUMENT" if "no readable text" in lowered else "INVALID_FILE"
        raise JobSourceError(
            "No readable text was found in this file. It may be a scanned image, corrupt or password-protected.",
            code=code,
            status=422,
        ) from exc
    text = (result.extracted_text or "").strip()
    if not text:
        raise JobSourceError("No readable text was found in the job description file.", code="SCANNED_DOCUMENT", status=422)
    from .scoring import extract_job_title

    return {
        "raw_text": text,
        "title": extract_job_title(text),
        "company": "",
        "requires_review": True,
        "warnings": ["Text was extracted from your uploaded file. Review it before running the match analysis."],
        "extraction_method": result.method,
    }


def source_hash_for(*, raw_text: str, source_url: str = "", opportunity_kind: str = "", opportunity_ref_id: Optional[int] = None) -> str:
    seed = "\n".join([
        re.sub(r"\s+", " ", (raw_text or "").strip().lower()),
        source_url or "",
        str(opportunity_kind or ""),
        str(opportunity_ref_id or ""),
    ])
    return sha256(seed.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Persistent job snapshot service
# ---------------------------------------------------------------------------
class JobSnapshotError(JobSourceError):
    pass


def _clean_job_text(text: str) -> str:
    cleaned = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    lines = [re.sub(r"[ \t\f\v\u00a0]+", " ", line).strip() for line in cleaned.split("\n")]
    result: List[str] = []
    for line in lines:
        if not line:
            if result and result[-1] != "":
                result.append("")
            continue
        result.append(line)
    return "\n".join(result).strip()


def _parse_requirements_for_snapshot(text: str, *, title: Optional[str], metadata: Optional[dict]) -> dict:
    from .scoring import extract_job_requirements, extract_job_title

    resolved_title = clean_inline(title, max_length=400) or extract_job_title(text)
    parsed = extract_job_requirements(text, title_hint=resolved_title or None, metadata=metadata or {})
    if resolved_title and not parsed.get("title"):
        parsed["title"] = resolved_title
    return parsed


def get_owned_snapshot(user_id: int, snapshot_id: int) -> Any:
    from src.models.resume_intelligence import ResumeJobSnapshot

    snapshot = ResumeJobSnapshot.query.filter_by(id=snapshot_id, user_id=user_id).first()
    if not snapshot:
        raise JobSnapshotError("Job snapshot not found.", code="JOB_SNAPSHOT_NOT_FOUND", status=404)
    return snapshot


def list_snapshots(user_id: int, *, limit: int = 50) -> List[Any]:
    from src.models.resume_intelligence import ResumeJobSnapshot

    return (
        ResumeJobSnapshot.query.filter_by(user_id=user_id)
        .order_by(ResumeJobSnapshot.created_at.desc(), ResumeJobSnapshot.id.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )


def create_or_reuse_snapshot(
    user_id: int,
    *,
    source_type: str,
    raw_text: str,
    title: Optional[str] = None,
    company: Optional[str] = None,
    location: Optional[str] = None,
    source_url: Optional[str] = None,
    opportunity_kind: Optional[str] = None,
    opportunity_ref_id: Optional[int] = None,
    requires_review: bool = False,
    metadata: Optional[dict] = None,
) -> tuple:
    """Create a snapshot or reuse an identical one for the same user.

    Returns ``(snapshot, created)``.
    """
    from src.models.resume_intelligence import ResumeJobSnapshot
    from src.models.user import db

    cleaned = _clean_job_text(raw_text)
    if not cleaned:
        raise JobSnapshotError("Job description text is required.", code="JOB_TEXT_REQUIRED", status=422)
    if word_count(cleaned) < 8:
        raise JobSnapshotError(
            "The job description is too short to analyse. Paste the full description or add more detail.",
            code="JOB_TEXT_TOO_SHORT",
            status=422,
        )
    source_type = str(source_type or "").upper()
    if source_type not in ("OPPORTUNITY", "PASTED", "UPLOAD", "URL"):
        raise JobSnapshotError("Unknown job source type.", code="INVALID_SOURCE_TYPE", status=422)
    meta = dict(metadata or {})
    resolved_title = clean_inline(title, max_length=400)
    resolved_company = clean_inline(company, max_length=300)
    resolved_location = clean_inline(location, max_length=255)
    if source_type == "OPPORTUNITY" and opportunity_ref_id:
        meta.setdefault("opportunity_kind", opportunity_kind)
        meta.setdefault("opportunity_ref_id", int(opportunity_ref_id))
    source_hash = source_hash_for(
        raw_text=cleaned, source_url=source_url or "",
        opportunity_kind=opportunity_kind or "", opportunity_ref_id=opportunity_ref_id,
    )
    existing = ResumeJobSnapshot.query.filter_by(user_id=user_id, source_hash=source_hash).first()
    if existing:
        # Return the existing snapshot untouched (it may contain reviewed edits),
        # but fill blank display metadata when the source now supplies it.
        changed = False
        if not existing.title and resolved_title:
            existing.title = resolved_title
            changed = True
        if not existing.company and resolved_company:
            existing.company = resolved_company
            changed = True
        if not existing.location and resolved_location:
            existing.location = resolved_location
            changed = True
        if changed:
            db.session.commit()
        return existing, False

    parsed = _parse_requirements_for_snapshot(cleaned, title=resolved_title, metadata=meta)
    if not resolved_title:
        resolved_title = clean_inline(parsed.get("title"), max_length=400)
    snapshot = ResumeJobSnapshot(
        user_id=user_id,
        source_type=source_type,
        opportunity_kind=opportunity_kind,
        opportunity_ref_id=opportunity_ref_id,
        title=resolved_title or None,
        company=resolved_company or None,
        location=resolved_location or None,
        source_url=(source_url or None),
        raw_text=cleaned,
        cleaned_text=cleaned,
        parsed_json=json.dumps(parsed, ensure_ascii=False, default=str),
        source_hash=source_hash,
        requires_review=bool(requires_review),
        metadata_json=json.dumps(meta, ensure_ascii=False, default=str),
    )
    db.session.add(snapshot)
    db.session.commit()
    return snapshot, True


def create_opportunity_snapshot(user_id: int, *, opportunity_kind: str, opportunity_ref_id: int) -> tuple:
    data = build_opportunity_snapshot(opportunity_kind, opportunity_ref_id)
    return create_or_reuse_snapshot(
        user_id,
        source_type="OPPORTUNITY",
        raw_text=data["raw_text"],
        title=data["title"],
        company=data["company"],
        location=data["location"],
        source_url=data.get("source_url"),
        opportunity_kind=data.get("opportunity_kind"),
        opportunity_ref_id=data.get("opportunity_ref_id"),
        requires_review=False,
        metadata=data.get("metadata"),
    )


def create_pasted_snapshot(
    user_id: int,
    *,
    text: str,
    title: Optional[str] = None,
    company: Optional[str] = None,
    location: Optional[str] = None,
    source_url: Optional[str] = None,
) -> tuple:
    return create_or_reuse_snapshot(
        user_id,
        source_type="PASTED",
        raw_text=text,
        title=title,
        company=company,
        location=location,
        source_url=source_url,
        requires_review=False,
        metadata={"input": "pasted"},
    )


def create_upload_snapshot(user_id: int, *, filename: str, payload: bytes, title: Optional[str] = None) -> tuple:
    extracted = extract_job_text_from_upload(filename, payload)
    return create_or_reuse_snapshot(
        user_id,
        source_type="UPLOAD",
        raw_text=extracted["raw_text"],
        title=title or extracted.get("title"),
        company=extracted.get("company"),
        location=extracted.get("location"),
        requires_review=True,
        metadata={
            "filename": filename,
            "extraction_method": extracted.get("extraction_method"),
            "warnings": extracted.get("warnings", []),
        },
    )


def create_url_snapshot(user_id: int, *, url: str, title: Optional[str] = None) -> tuple:
    fetched = fetch_job_url(url)
    return create_or_reuse_snapshot(
        user_id,
        source_type="URL",
        raw_text=fetched["raw_text"],
        title=title or fetched.get("title"),
        company=fetched.get("company"),
        location=fetched.get("location"),
        source_url=fetched.get("source_url"),
        requires_review=True,
        metadata={
            "extraction_method": fetched.get("extraction_method"),
            "warnings": fetched.get("warnings", []),
            "fetched_url": fetched.get("source_url"),
        },
    )


def update_snapshot(
    snapshot: Any,
    *,
    title: Optional[str] = None,
    company: Optional[str] = None,
    location: Optional[str] = None,
    raw_text: Optional[str] = None,
    source_url: Optional[str] = None,
    mark_for_review: bool = False,
) -> Any:
    from src.models.resume_intelligence import ResumeJobSnapshot
    from src.models.user import db

    changed_text = False
    if title is not None:
        snapshot.title = clean_inline(title, max_length=400) or None
    if company is not None:
        snapshot.company = clean_inline(company, max_length=300) or None
    if location is not None:
        snapshot.location = clean_inline(location, max_length=255) or None
    if source_url is not None:
        snapshot.source_url = clean_inline(source_url, max_length=1200) or None
    if raw_text is not None:
        cleaned = _clean_job_text(raw_text)
        if not cleaned or word_count(cleaned) < 8:
            raise JobSnapshotError(
                "The job description is too short to analyse. Add more detail.",
                code="JOB_TEXT_TOO_SHORT", status=422,
            )
        new_hash = source_hash_for(
            raw_text=cleaned, source_url=snapshot.source_url or "",
            opportunity_kind=snapshot.opportunity_kind or "",
            opportunity_ref_id=snapshot.opportunity_ref_id,
        )
        if new_hash != snapshot.source_hash:
            clash = ResumeJobSnapshot.query.filter_by(user_id=snapshot.user_id, source_hash=new_hash).first()
            if clash and clash.id != snapshot.id:
                raise JobSnapshotError(
                    "An identical job description already exists in your workspace.",
                    code="JOB_SNAPSHOT_DUPLICATE", status=409,
                )
        snapshot.raw_text = cleaned
        snapshot.cleaned_text = cleaned
        snapshot.source_hash = new_hash
        changed_text = True
    if changed_text or mark_for_review:
        parsed = _parse_requirements_for_snapshot(snapshot.cleaned_text or snapshot.raw_text, title=snapshot.title, metadata=snapshot.get_metadata())
        if snapshot.title and not parsed.get("title"):
            parsed["title"] = snapshot.title
        snapshot.parsed_json = json.dumps(parsed, ensure_ascii=False, default=str)
        if not snapshot.title:
            snapshot.title = clean_inline(parsed.get("title"), max_length=400) or None
        snapshot.requires_review = True
    db.session.commit()
    return snapshot


def confirm_snapshot(
    snapshot: Any,
    *,
    title: Optional[str] = None,
    company: Optional[str] = None,
    location: Optional[str] = None,
    raw_text: Optional[str] = None,
) -> Any:
    from src.models.resume_intelligence import ResumeJobSnapshot
    from src.models.user import db

    if title is not None:
        snapshot.title = clean_inline(title, max_length=400) or None
    if company is not None:
        snapshot.company = clean_inline(company, max_length=300) or None
    if location is not None:
        snapshot.location = clean_inline(location, max_length=255) or None
    if raw_text is not None:
        cleaned = _clean_job_text(raw_text)
        if not cleaned or word_count(cleaned) < 8:
            raise JobSnapshotError(
                "The job description is too short to analyse. Add more detail.",
                code="JOB_TEXT_TOO_SHORT", status=422,
            )
        new_hash = source_hash_for(
            raw_text=cleaned, source_url=snapshot.source_url or "",
            opportunity_kind=snapshot.opportunity_kind or "",
            opportunity_ref_id=snapshot.opportunity_ref_id,
        )
        clash = ResumeJobSnapshot.query.filter_by(user_id=snapshot.user_id, source_hash=new_hash).first()
        if clash and clash.id != snapshot.id:
            raise JobSnapshotError(
                "An identical job description already exists in your workspace.",
                code="JOB_SNAPSHOT_DUPLICATE", status=409,
            )
        snapshot.raw_text = cleaned
        snapshot.cleaned_text = cleaned
        snapshot.source_hash = new_hash
    parsed = _parse_requirements_for_snapshot(snapshot.cleaned_text or snapshot.raw_text, title=snapshot.title, metadata=snapshot.get_metadata())
    if snapshot.title and not parsed.get("title"):
        parsed["title"] = snapshot.title
    if not snapshot.title:
        snapshot.title = clean_inline(parsed.get("title"), max_length=400) or None
    snapshot.parsed_json = json.dumps(parsed, ensure_ascii=False, default=str)
    snapshot.requires_review = False
    meta = snapshot.get_metadata()
    meta["confirmed_at"] = __import__("datetime").datetime.utcnow().isoformat() + "Z"
    snapshot.metadata_json = json.dumps(meta, ensure_ascii=False, default=str)
    db.session.commit()
    return snapshot


def snapshot_job_metadata(snapshot: Any) -> dict:
    return {
        "title": snapshot.title or "",
        "company": snapshot.company or "",
        "location": snapshot.location or "",
        "source_url": snapshot.source_url or "",
    }
