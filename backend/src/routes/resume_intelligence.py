"""TalentSphere Resume Intelligence Engine API.

Blueprint ``/api/resume-intelligence`` (native, additive). All routes require a
valid JWT, restrict access to job seekers/admins, enforce ``user_id`` ownership
on every lookup, and return JSON errors shaped ``{success, error, code}``.

AI-costing operations are rate-limited with the shared career limiter. Scoring,
optimization review (accept/reject/manual edit/recalculation), document
versions, exports and ATS checks are deterministic and never consume AI quota
or call a provider.
"""

from __future__ import annotations

import io
from typing import Any, Optional

from flask import Blueprint, current_app, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from src.config.resume_intelligence import (
    RI_ALLOWED_UPLOAD_EXTENSIONS,
    RI_BUILDER_TEMPLATES,
    RI_COVER_LETTER_ACTIONS,
    RI_DEFAULT_TEMPLATE_KEY,
    RI_DEFAULT_WEIGHTS,
    RI_DISCLAIMER,
    RI_ENGINE_VERSION,
    RI_FREE_LIMITS,
    RI_MAX_UPLOAD_BYTES,
    RI_OPTIMIZATION_ACTIONS,
)
from src.models.opportunity_platform import Conversation
from src.models.resume_intelligence import (
    ResumeJobSnapshot,
    ResumeMatchReport,
    ResumeOptimizationSession,
)
from src.models.user import db
from src.routes.auth import role_required, token_required
from src.routes.cv_builder import limiter as ri_limiter
from src.services.opportunity_service import discover_opportunities, json_dump
from src.services.resume_intelligence.agent import ResumeAgentService
from src.services.resume_intelligence.cover_letter import (
    TONES,
    CoverLetterError,
    create_cover_letter,
    get_owned_cover_letter,
    revise_cover_letter,
    save_cover_letter,
    update_cover_letter_content,
)
from src.services.resume_intelligence.documents import (
    DocumentError,
    ats_check_document,
    builder_templates_payload,
    create_document,
    create_uploaded_resume,
    duplicate_document,
    export_document,
    get_owned_document,
    get_owned_upload,
    get_version,
    list_documents,
    list_versions,
    read_upload_bytes,
    restore_document,
    restore_version,
    save_version,
    section_type_options,
    soft_delete_document,
    update_document_attributes,
    update_document_content,
    update_parsed_document,
    normalize_content,
)
from src.services.resume_intelligence.job_sources import (
    JobSnapshotError,
    JobSourceError,
    confirm_snapshot,
    create_opportunity_snapshot,
    create_pasted_snapshot,
    create_upload_snapshot,
    create_url_snapshot,
    get_owned_snapshot,
    list_snapshots,
    update_snapshot,
)
from src.services.resume_intelligence.matching import (
    MatchReportError,
    create_match_report,
    delete_report,
    get_owned_report,
    list_reports,
    preview_match_report,
    report_payload,
)
from src.services.resume_intelligence.optimization import (
    OptimizationError,
    accept_proposal,
    commit_session,
    create_session,
    generate_proposals,
    get_owned_proposal,
    get_owned_session,
    manual_edit,
    recalculate_session,
    reject_proposal,
    restore_proposal,
    session_payload,
)
from src.services.resume_intelligence.parser import (
    ResumeParseError,
    normalize_cover_letter_content,
    normalize_resume_content,
)
from src.services.resume_intelligence.passport import build_resume_content_from_passport
from src.services.resume_intelligence.scoring import ScoringConfigError
from src.services.resume_intelligence.usage import (
    ResumeEntitlementError,
    ResumeUsageService,
)

resume_intelligence_bp = Blueprint(
    "resume_intelligence", __name__, url_prefix="/api/resume-intelligence"
)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class RouteError(RuntimeError):
    def __init__(self, message: str, *, code: str = "RI_VALIDATION_ERROR", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


def _error(message: str, code: str, status: int, **extra):
    payload = {"success": False, "error": message, "message": message, "code": code}
    payload.update({k: v for k, v in extra.items() if v is not None})
    return jsonify(payload), status


@resume_intelligence_bp.errorhandler(RouteError)
def _handle_route_error(error: RouteError):
    return _error(str(error), error.code, error.status)


@resume_intelligence_bp.errorhandler(ResumeEntitlementError)
def _handle_entitlement(error: ResumeEntitlementError):
    return _error(
        str(error),
        getattr(error, "code", "RI_ENTITLEMENT_REQUIRED"),
        402,
        usage=getattr(error, "usage", None) or {},
    )


@resume_intelligence_bp.errorhandler(ResumeParseError)
def _handle_parse_error(error: ResumeParseError):
    return _error(
        str(error),
        getattr(error, "code", "PARSE_FAILED"),
        422,
        details=getattr(error, "details", None) or {},
    )


@resume_intelligence_bp.errorhandler(ScoringConfigError)
def _handle_scoring_config(error: ScoringConfigError):
    return _error(str(error), "INVALID_SCORING_CONFIG", 422)


@resume_intelligence_bp.errorhandler(JobSnapshotError)
@resume_intelligence_bp.errorhandler(JobSourceError)
@resume_intelligence_bp.errorhandler(DocumentError)
@resume_intelligence_bp.errorhandler(MatchReportError)
@resume_intelligence_bp.errorhandler(OptimizationError)
@resume_intelligence_bp.errorhandler(CoverLetterError)
def _handle_domain_error(error):
    db.session.rollback()
    return _error(
        str(error),
        getattr(error, "code", "RI_ERROR"),
        int(getattr(error, "status", 400) or 400),
    )


@resume_intelligence_bp.errorhandler(429)
def _handle_rate_limit(error):
    retry_after = getattr(error, "retry_after", None)
    return _error(
        "Too many Resume Intelligence requests. Please wait before retrying.",
        "RATE_LIMITED",
        429,
        retry_after_seconds=int(retry_after) if retry_after else 60,
    ), 429


@resume_intelligence_bp.errorhandler(Exception)
def _handle_unexpected(error):
    if isinstance(error, HTTPException):
        return error
    db.session.rollback()
    current_app.logger.exception("Resume Intelligence request failed", exc_info=error)
    return _error(
        "Resume Intelligence is temporarily unavailable. Please try again.",
        "RI_INTERNAL_ERROR",
        500,
    )


# ---------------------------------------------------------------------------
# Request helpers
# ---------------------------------------------------------------------------
def _body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default


def _to_int(value: Any, name: str, *, minimum: Optional[int] = None, maximum: Optional[int] = None) -> int:
    if value is None or value == "":
        raise RouteError(f"{name} is required.", code="MISSING_FIELD", status=422)
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise RouteError(f"{name} must be an integer.", code="INVALID_FIELD", status=422)
    if minimum is not None and number < minimum:
        raise RouteError(f"{name} must be at least {minimum}.", code="INVALID_FIELD", status=422)
    if maximum is not None and number > maximum:
        raise RouteError(f"{name} must be at most {maximum}.", code="INVALID_FIELD", status=422)
    return number


def _optional_int(value: Any, name: str, *, minimum: Optional[int] = None, maximum: Optional[int] = None) -> Optional[int]:
    if value is None or value == "":
        return None
    return _to_int(value, name, minimum=minimum, maximum=maximum)


def _arg_int(name: str, *, default: Optional[int] = None, minimum: Optional[int] = None, maximum: Optional[int] = None) -> Optional[int]:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    return _to_int(raw, name, minimum=minimum, maximum=maximum)


def _file_from_request(*names: str):
    if not request.files:
        return None
    for name in names:
        candidate = request.files.get(name)
        if candidate is not None and candidate.filename:
            return candidate
    for candidate in request.files.values():
        if candidate is not None and candidate.filename:
            return candidate
    return None


def _read_limited(file_storage, max_bytes: int) -> bytes:
    if file_storage is None or not (file_storage.filename or "").strip():
        raise RouteError("Choose a file to upload.", code="FILE_REQUIRED", status=422)
    try:
        payload = file_storage.stream.read(max_bytes + 1)
    except Exception as exc:  # pragma: no cover - defensive around stream errors
        raise RouteError(f"The upload could not be read: {exc}", code="UPLOAD_READ_FAILED", status=400)
    if len(payload) > max_bytes:
        mb = max_bytes // (1024 * 1024)
        raise RouteError(
            f"The file is larger than the {mb} MB limit.",
            code="FILE_TOO_LARGE",
            status=413,
        )
    if not payload:
        raise RouteError("The uploaded file is empty.", code="EMPTY_FILE", status=422)
    return payload


def _sync_default_context(user_id: int, **fields) -> None:
    """Keep the user's default Resume Intelligence working context fresh."""
    try:
        ResumeAgentService.update_context(user_id, 0, **fields)
    except Exception:
        db.session.rollback()


def _disclaimer() -> str:
    return RI_DISCLAIMER


# ---------------------------------------------------------------------------
# Metadata / templates
# ---------------------------------------------------------------------------
@resume_intelligence_bp.route("/templates", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def templates(current_user):
    default_builder = next(
        (item["key"] for item in RI_BUILDER_TEMPLATES if item["template_key"] == RI_DEFAULT_TEMPLATE_KEY),
        "traditional",
    )
    return jsonify({
        "success": True,
        "templates": builder_templates_payload(),
        "section_types": section_type_options(),
        "default_template": RI_DEFAULT_TEMPLATE_KEY,
        "default_builder": default_builder,
        "weights": dict(RI_DEFAULT_WEIGHTS),
        "free_limits": dict(RI_FREE_LIMITS),
        "disclaimer": _disclaimer(),
        "engine_version": RI_ENGINE_VERSION,
        "cover_letter_actions": list(RI_COVER_LETTER_ACTIONS),
        "optimization_actions": list(RI_OPTIMIZATION_ACTIONS),
        "cover_letter_tones": list(TONES),
        "upload": {
            "extensions": list(RI_ALLOWED_UPLOAD_EXTENSIONS),
            "max_bytes": RI_MAX_UPLOAD_BYTES,
            "accept": ".pdf,.docx,.txt",
        },
    })


# ---------------------------------------------------------------------------
# Resume uploads
# ---------------------------------------------------------------------------
@resume_intelligence_bp.route("/resumes/upload", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
@ri_limiter.limit("20 per minute")
def upload_resume(current_user):
    file_storage = _file_from_request("file", "resume", "document")
    payload = _read_limited(file_storage, RI_MAX_UPLOAD_BYTES)
    result = create_uploaded_resume(
        current_user,
        filename=file_storage.filename,
        payload=payload,
        claimed_mime=file_storage.mimetype,
    )
    document = result["document"]
    upload = result["upload"]
    parse = result["parse"]
    parse_meta = parse.get("metadata") or {}
    return jsonify({
        "success": True,
        "document": document.to_dict(include_content=True),
        "upload": upload.to_dict(include_text=True),
        "parse": parse,
        "requires_review": bool(parse.get("requires_review")),
        "confidence": parse_meta.get("confidence"),
        "low_confidence_fields": parse_meta.get("low_confidence_fields") or [],
        "diagnostics": parse_meta.get("diagnostics") or {},
        "warnings": parse_meta.get("warnings") or [],
        "disclaimer": _disclaimer(),
    }), 201


@resume_intelligence_bp.route("/resumes/uploads/<int:upload_id>/preview", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def preview_upload(current_user, upload_id: int):
    upload = get_owned_upload(current_user.id, upload_id)
    payload = read_upload_bytes(upload)
    download = _as_bool(request.args.get("download"), False)
    response = send_file(
        io.BytesIO(payload),
        mimetype=upload.content_type or "application/octet-stream",
        as_attachment=download,
        download_name=upload.filename,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response


@resume_intelligence_bp.route("/resumes/parsed/<int:document_id>", methods=["PATCH"])
@token_required
@role_required("job_seeker", "admin")
def correct_parsed_resume(current_user, document_id: int):
    data = _body()
    content = data.get("content")
    if not isinstance(content, dict):
        raise RouteError("Provide the corrected resume content object.", code="CONTENT_REQUIRED", status=422)
    document = update_parsed_document(
        current_user,
        document_id,
        content,
        mark_reviewed=_as_bool(data.get("mark_reviewed", True), True),
    )
    if data.get("title"):
        document = update_document_attributes(document, title=data.get("title"))
    return jsonify({
        "success": True,
        "document": document.to_dict(include_content=True),
        "requires_review": False,
        "message": "Parsed resume content saved and marked as reviewed.",
    })


# ---------------------------------------------------------------------------
# Job snapshots
# ---------------------------------------------------------------------------
@resume_intelligence_bp.route("/opportunities/search", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def search_opportunities(current_user):
    q = (request.args.get("q") or "").strip()
    limit = _arg_int("limit", default=10, minimum=1, maximum=25) or 10
    result = discover_opportunities(
        {"q": q, "kind": "job", "per_page": limit, "page": 1}, user=current_user
    )
    items = []
    for item in (result.get("items") or [])[:limit]:
        org = (item.get("organization") or {}).get("name") or (item.get("source") or {}).get("name") or ""
        location = (item.get("location") or {}).get("display") or ""
        items.append({
            "kind": item.get("kind") or "job",
            "ref_id": item.get("ref_id"),
            "title": item.get("title") or "",
            "company": org,
            "location": location,
            "employment_type": item.get("employment_type"),
            "opportunity_type": item.get("opportunity_type"),
            "opportunity_type_label": item.get("opportunity_type_label"),
            "url": item.get("url"),
        })
    return jsonify({
        "success": True,
        "items": items,
        "total": (result.get("pagination") or {}).get("total", len(items)),
    })


@resume_intelligence_bp.route("/jobs/snapshot", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
@ri_limiter.limit("40 per minute")
def create_job_snapshot(current_user):
    file_storage = _file_from_request("file", "job", "document") if request.files else None
    if file_storage is not None:
        payload = _read_limited(file_storage, RI_MAX_UPLOAD_BYTES)
        snapshot, created = create_upload_snapshot(
            current_user.id,
            filename=file_storage.filename,
            payload=payload,
            title=request.form.get("title") or None,
        )
    else:
        data = _body()
        source = str(data.get("source_type") or "").strip().upper()
        if source == "OPPORTUNITY" or (not source and data.get("opportunity_ref_id") is not None):
            kind = str(data.get("opportunity_kind") or "job").strip().lower()
            ref_id = _to_int(data.get("opportunity_ref_id"), "opportunity_ref_id", minimum=1)
            snapshot, created = create_opportunity_snapshot(
                current_user.id, opportunity_kind=kind, opportunity_ref_id=ref_id
            )
        elif source == "URL" or (not source and data.get("url")):
            snapshot, created = create_url_snapshot(
                current_user.id, url=str(data.get("url") or ""), title=data.get("title")
            )
        elif source in ("", "PASTED") or data.get("raw_text") or data.get("text"):
            text = data.get("raw_text") or data.get("text") or data.get("description") or ""
            snapshot, created = create_pasted_snapshot(
                current_user.id,
                text=str(text),
                title=data.get("title"),
                company=data.get("company"),
                location=data.get("location"),
                source_url=data.get("source_url"),
            )
        else:
            raise RouteError(
                "Unsupported job source. Use OPPORTUNITY, PASTED, UPLOAD or URL.",
                code="INVALID_SOURCE_TYPE",
                status=422,
            )
    _sync_default_context(
        current_user.id,
        job_snapshot_id=snapshot.id,
        opportunity_kind=snapshot.opportunity_kind,
        opportunity_ref_id=snapshot.opportunity_ref_id,
    )
    return jsonify({
        "success": True,
        "created": bool(created),
        "snapshot": snapshot.to_dict(include_text=True),
        "requires_review": bool(snapshot.requires_review),
    }), (201 if created else 200)


@resume_intelligence_bp.route("/jobs/snapshots", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def job_snapshots(current_user):
    rows = list_snapshots(current_user.id, limit=_arg_int("limit", default=50, minimum=1, maximum=100) or 50)
    return jsonify({
        "success": True,
        "snapshots": [row.to_dict(include_text=False) for row in rows],
        "total": len(rows),
    })


@resume_intelligence_bp.route("/jobs/snapshots/<int:snapshot_id>", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def job_snapshot_detail(current_user, snapshot_id: int):
    snapshot = get_owned_snapshot(current_user.id, snapshot_id)
    return jsonify({
        "success": True,
        "snapshot": snapshot.to_dict(include_text=True),
        "requires_review": bool(snapshot.requires_review),
    })


@resume_intelligence_bp.route("/jobs/snapshots/<int:snapshot_id>", methods=["PATCH"])
@token_required
@role_required("job_seeker", "admin")
def edit_job_snapshot(current_user, snapshot_id: int):
    snapshot = get_owned_snapshot(current_user.id, snapshot_id)
    data = _body()
    kwargs: dict = {}
    for key in ("title", "company", "location", "raw_text", "source_url"):
        if key in data:
            kwargs[key] = data.get(key)
    if _as_bool(data.get("mark_for_review"), False):
        kwargs["mark_for_review"] = True
    if not kwargs:
        raise RouteError("Nothing to update.", code="NOTHING_TO_UPDATE", status=422)
    snapshot = update_snapshot(snapshot, **kwargs)
    return jsonify({
        "success": True,
        "snapshot": snapshot.to_dict(include_text=True),
        "requires_review": bool(snapshot.requires_review),
    })


@resume_intelligence_bp.route("/jobs/snapshots/<int:snapshot_id>/confirm", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
def confirm_job_snapshot(current_user, snapshot_id: int):
    snapshot = get_owned_snapshot(current_user.id, snapshot_id)
    data = _body()
    kwargs: dict = {}
    for key in ("title", "company", "location", "raw_text"):
        if key in data:
            kwargs[key] = data.get(key)
    snapshot = confirm_snapshot(snapshot, **kwargs)
    return jsonify({
        "success": True,
        "snapshot": snapshot.to_dict(include_text=True),
        "requires_review": False,
        "message": "Job description confirmed and ready for analysis.",
    })


# ---------------------------------------------------------------------------
# Match reports
# ---------------------------------------------------------------------------
def _weights_from(data: dict):
    weights = data.get("weights")
    return weights if isinstance(weights, dict) else None


@resume_intelligence_bp.route("/match-reports", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
@ri_limiter.limit("30 per minute")
def create_report(current_user):
    data = _body()
    document_id = _to_int(data.get("document_id"), "document_id", minimum=1)
    job_snapshot_id = _to_int(data.get("job_snapshot_id"), "job_snapshot_id", minimum=1)
    row, report = create_match_report(
        current_user.id,
        document_id=document_id,
        job_snapshot_id=job_snapshot_id,
        weights=_weights_from(data),
        exclude_keywords=data.get("exclude_keywords"),
        consume_quota=True,
    )
    snapshot = row.job_snapshot
    _sync_default_context(
        current_user.id,
        resume_document_id=row.document_id,
        resume_version_number=row.document_version_number,
        job_snapshot_id=row.job_snapshot_id,
        match_report_id=row.id,
        opportunity_kind=snapshot.opportunity_kind if snapshot else None,
        opportunity_ref_id=snapshot.opportunity_ref_id if snapshot else None,
    )
    return jsonify({
        "success": True,
        "report": report_payload(row, include_report=True),
        "quota": ResumeUsageService.summary(current_user.id)["usage"]["match_report"],
        "disclaimer": _disclaimer(),
    }), 201


@resume_intelligence_bp.route("/match-reports/preview", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
@ri_limiter.limit("120 per minute")
def preview_report(current_user):
    data = _body()
    doc_id = _optional_int(data.get("document_id"), "document_id", minimum=1)
    content = data.get("content")
    if doc_id is None and content is None:
        raise RouteError("Provide a resume document or resume content.", code="RESUME_REQUIRED", status=422)
    if content is not None and not isinstance(content, dict):
        raise RouteError("Resume content must be an object.", code="INVALID_CONTENT", status=422)
    snap_id = _optional_int(data.get("job_snapshot_id"), "job_snapshot_id", minimum=1)
    job_text = data.get("job_text")
    if snap_id is None and not (job_text and str(job_text).strip()):
        raise RouteError("Provide a job snapshot or job text.", code="JOB_REQUIRED", status=422)
    result = preview_match_report(
        current_user.id,
        document_id=doc_id,
        content=content,
        job_snapshot_id=snap_id,
        job_text=str(job_text) if job_text is not None else None,
        job_title=data.get("job_title"),
        weights=_weights_from(data),
        exclude_keywords=data.get("exclude_keywords"),
    )
    return jsonify({"success": True, **result, "disclaimer": _disclaimer()})


@resume_intelligence_bp.route("/match-reports", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def reports_list(current_user):
    rows = list_reports(
        current_user.id,
        document_id=_arg_int("document_id", minimum=1),
        job_snapshot_id=_arg_int("job_snapshot_id", minimum=1),
        limit=_arg_int("limit", default=50, minimum=1, maximum=100) or 50,
    )
    items = [report_payload(row, include_report=False) for row in rows]
    return jsonify({"success": True, "reports": items, "total": len(items)})


@resume_intelligence_bp.route("/match-reports/<int:report_id>", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def report_detail(current_user, report_id: int):
    row = get_owned_report(current_user.id, report_id)
    payload = report_payload(row, include_report=True)
    snapshot = row.job_snapshot
    if snapshot is not None:
        payload["job_snapshot"] = snapshot.to_dict(include_text=False)
    return jsonify({"success": True, "report": payload, "disclaimer": _disclaimer()})


@resume_intelligence_bp.route("/match-reports/<int:report_id>", methods=["DELETE"])
@token_required
@role_required("job_seeker", "admin")
def report_delete(current_user, report_id: int):
    delete_report(current_user.id, report_id)
    return jsonify({"success": True, "deleted": report_id})


# ---------------------------------------------------------------------------
# Optimization studio
# ---------------------------------------------------------------------------
@resume_intelligence_bp.route("/optimizations", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
@ri_limiter.limit("30 per minute")
def optimization_create(current_user):
    data = _body()
    document_id = _to_int(data.get("document_id"), "document_id", minimum=1)
    job_snapshot_id = _to_int(data.get("job_snapshot_id"), "job_snapshot_id", minimum=1)
    session, _before = create_session(
        current_user.id,
        document_id=document_id,
        job_snapshot_id=job_snapshot_id,
        match_report_id=_optional_int(data.get("match_report_id"), "match_report_id", minimum=1),
        weights=_weights_from(data),
        exclude_keywords=data.get("exclude_keywords"),
    )
    generate = _as_bool(data.get("generate", data.get("generate_proposals")), True)
    ai_info = None
    created = 0
    if generate:
        result = generate_proposals(
            session,
            sections=data.get("sections") if isinstance(data.get("sections"), list) else None,
            use_ai=_as_bool(data.get("use_ai", True), True),
        )
        ai_info = result.get("ai")
        created = result.get("created", 0)
        session = get_owned_session(current_user.id, session.id)
    payload = session_payload(session, include_proposals=True)
    snapshot = session.job_snapshot
    _sync_default_context(
        current_user.id,
        resume_document_id=session.document_id,
        resume_version_number=int(session.document.current_version_number or 0) if session.document else None,
        job_snapshot_id=session.job_snapshot_id,
        optimization_session_id=session.id,
        match_report_id=session.match_report_id,
        opportunity_kind=snapshot.opportunity_kind if snapshot else None,
        opportunity_ref_id=snapshot.opportunity_ref_id if snapshot else None,
    )
    return jsonify({
        "success": True,
        "created": created,
        "session": payload,
        "proposals": payload.get("proposals") or [],
        "ai": ai_info,
        "disclaimer": _disclaimer(),
    }), 201


@resume_intelligence_bp.route("/optimizations", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def optimization_list(current_user):
    query = ResumeOptimizationSession.query.filter_by(user_id=current_user.id)
    document_id = _arg_int("document_id", minimum=1)
    job_snapshot_id = _arg_int("job_snapshot_id", minimum=1)
    status = (request.args.get("status") or "").strip().upper()
    if document_id is not None:
        query = query.filter(ResumeOptimizationSession.document_id == document_id)
    if job_snapshot_id is not None:
        query = query.filter(ResumeOptimizationSession.job_snapshot_id == job_snapshot_id)
    if status:
        query = query.filter(ResumeOptimizationSession.status == status)
    rows = (
        query.order_by(ResumeOptimizationSession.updated_at.desc(), ResumeOptimizationSession.id.desc())
        .limit(100)
        .all()
    )
    return jsonify({
        "success": True,
        "sessions": [row.to_summary() for row in rows],
        "total": len(rows),
    })


@resume_intelligence_bp.route("/optimizations/<int:session_id>", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def optimization_detail(current_user, session_id: int):
    session = get_owned_session(current_user.id, session_id)
    payload = session_payload(session, include_proposals=True)
    snapshot = session.job_snapshot
    if snapshot is not None:
        payload["job_snapshot"] = snapshot.to_dict(include_text=False)
    return jsonify({"success": True, "session": payload, "disclaimer": _disclaimer()})


@resume_intelligence_bp.route("/optimizations/<int:session_id>/proposals", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
@ri_limiter.limit("40 per minute")
def optimization_generate(current_user, session_id: int):
    session = get_owned_session(current_user.id, session_id)
    data = _body()
    sections = None
    if isinstance(data.get("sections"), list):
        sections = [str(item) for item in data["sections"] if str(item).strip()]
    elif data.get("section"):
        sections = [str(data["section"])]
    elif data.get("section_id"):
        sections = [str(data["section_id"])]
    action = data.get("action")
    if action is not None and str(action).strip().lower() not in RI_OPTIMIZATION_ACTIONS:
        raise RouteError(
            "Unknown optimization action. Allowed: " + ", ".join(RI_OPTIMIZATION_ACTIONS) + ".",
            code="INVALID_ACTION",
            status=422,
        )
    result = generate_proposals(
        session, sections=sections, use_ai=_as_bool(data.get("use_ai", True), True)
    )
    session = get_owned_session(current_user.id, session_id)
    full = session_payload(session, include_proposals=True)
    ResumeAgentService.sync_contexts_for_session(session)
    return jsonify({
        "success": True,
        "created": result.get("created", 0),
        "proposals": result.get("proposals", []),
        "ai": result.get("ai"),
        "sections": sections,
        "session": full,
    })


def _optimization_decision(current_user, session_id: int, proposal_id: int, operation: str):
    session = get_owned_session(current_user.id, session_id)
    proposal = get_owned_proposal(session, proposal_id)
    if operation == "accept":
        result = accept_proposal(session, proposal)
    elif operation == "reject":
        result = reject_proposal(session, proposal)
    else:
        result = restore_proposal(session, proposal)
    session = get_owned_session(current_user.id, session_id)
    ResumeAgentService.sync_contexts_for_session(session)
    full = session_payload(session, include_proposals=True)
    result["session"] = full
    result["delta"] = round(float(session.after_score or 0) - float(session.before_score or 0), 1)
    return jsonify({"success": True, "operation": operation, **result})


@resume_intelligence_bp.route(
    "/optimizations/<int:session_id>/proposals/<int:proposal_id>/accept", methods=["POST"]
)
@token_required
@role_required("job_seeker", "admin")
def optimization_accept(current_user, session_id: int, proposal_id: int):
    return _optimization_decision(current_user, session_id, proposal_id, "accept")


@resume_intelligence_bp.route(
    "/optimizations/<int:session_id>/proposals/<int:proposal_id>/reject", methods=["POST"]
)
@token_required
@role_required("job_seeker", "admin")
def optimization_reject(current_user, session_id: int, proposal_id: int):
    return _optimization_decision(current_user, session_id, proposal_id, "reject")


@resume_intelligence_bp.route(
    "/optimizations/<int:session_id>/proposals/<int:proposal_id>/restore", methods=["POST"]
)
@token_required
@role_required("job_seeker", "admin")
def optimization_restore(current_user, session_id: int, proposal_id: int):
    return _optimization_decision(current_user, session_id, proposal_id, "restore")


@resume_intelligence_bp.route("/optimizations/<int:session_id>/manual-edit", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
def optimization_manual_edit(current_user, session_id: int):
    session = get_owned_session(current_user.id, session_id)
    data = _body()
    content = data.get("content") if "content" in data else None
    edit = data.get("edit") if isinstance(data.get("edit"), dict) else None
    if edit is None:
        # convenience payload from UI: section_title + replacement
        if data.get("section_title") or data.get("replacement") or data.get("text"):
            edit = {
                "target": {
                    "kind": "section_text",
                    "section_type": str(data.get("section_title") or "summary").strip().lower().replace(" ", "_"),
                    "section_title": data.get("section_title") or "Summary",
                },
                "text": data.get("replacement") or data.get("text") or "",
            }
    result = manual_edit(session, content=content, edit=edit)
    session = get_owned_session(current_user.id, session_id)
    ResumeAgentService.sync_contexts_for_session(session)
    result["session"] = session_payload(session, include_proposals=True)
    return jsonify({"success": True, **result, "disclaimer": _disclaimer()})


@resume_intelligence_bp.route("/optimizations/<int:session_id>/recalculate", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
def optimization_recalculate(current_user, session_id: int):
    session = get_owned_session(current_user.id, session_id)
    data = _body()
    result = recalculate_session(
        session,
        weights=_weights_from(data) if "weights" in data else None,
        exclude_keywords=data.get("exclude_keywords") if "exclude_keywords" in data else None,
    )
    session = get_owned_session(current_user.id, session_id)
    result["session"] = session_payload(session, include_proposals=True)
    result["delta"] = round(float(session.after_score or 0) - float(session.before_score or 0), 1)
    result["quota_consumed"] = False
    return jsonify({"success": True, **result})


@resume_intelligence_bp.route("/optimizations/<int:session_id>/commit", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
def optimization_commit(current_user, session_id: int):
    session = get_owned_session(current_user.id, session_id)
    data = _body()
    target = str(data.get("target") or "new_document").strip().lower()
    if target not in ("new_document", "version"):
        raise RouteError("target must be new_document or version.", code="INVALID_TARGET", status=422)
    result = commit_session(
        session,
        title=data.get("title"),
        target=target,
        note=data.get("note"),
    )
    session = get_owned_session(current_user.id, session_id)
    ResumeAgentService.sync_contexts_for_session(session)
    document = result["document"]
    payload = session_payload(session, include_proposals=True)
    return jsonify({
        "success": True,
        "document": document,
        "version": result.get("version"),
        "mode": result.get("mode"),
        "session": payload,
        "links": {
            "builder": f"/career/resume-intelligence/cv/{document['id']}",
            "documents": "/career/documents",
            "optimize": f"/career/resume-intelligence/optimize/{session.id}",
        },
    }), 201


# ---------------------------------------------------------------------------
# Documents: builder + workspace
# ---------------------------------------------------------------------------
def _blank_resume_content(current_user) -> dict:
    full_name = " ".join(
        part for part in (getattr(current_user, "first_name", "") or "", getattr(current_user, "last_name", "") or "") if part
    ).strip()
    return normalize_resume_content({
        "header": {
            "name": full_name,
            "professional_title": "",
            "email": getattr(current_user, "email", "") or "",
            "phone": getattr(current_user, "phone", "") or "",
            "location": getattr(current_user, "location", "") or "",
            "links": [],
        },
        "sections": [],
    })


def _blank_cover_letter_content(current_user) -> dict:
    full_name = " ".join(
        part for part in (getattr(current_user, "first_name", "") or "", getattr(current_user, "last_name", "") or "") if part
    ).strip()
    return normalize_cover_letter_content({
        "document_type": "COVER_LETTER",
        "header": {
            "name": full_name,
            "professional_title": "",
            "email": getattr(current_user, "email", "") or "",
            "phone": getattr(current_user, "phone", "") or "",
            "location": getattr(current_user, "location", "") or "",
            "links": [],
        },
        "recipient": {"company": "", "role": "", "address": "", "salutation": "Dear Hiring Manager,"},
        "subject": "",
        "body": {"paragraphs": [], "closing": "Sincerely,"},
    })


@resume_intelligence_bp.route("/documents", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
def document_create(current_user):
    data = _body()
    user_id = current_user.id
    snapshot = None
    job_snapshot_id = _optional_int(data.get("job_snapshot_id"), "job_snapshot_id", minimum=1)
    if job_snapshot_id is not None:
        snapshot = get_owned_snapshot(user_id, job_snapshot_id)

    duplicate_of = _optional_int(data.get("duplicate_of"), "duplicate_of", minimum=1)
    if duplicate_of is not None:
        original = get_owned_document(user_id, duplicate_of)
        copy = duplicate_document(
            original,
            user_id=user_id,
            title=data.get("title") or None,
            change_note=data.get("change_note") or f"Duplicated from document #{original.id}",
        )
        if snapshot is not None:
            copy.job_snapshot_id = snapshot.id
            copy.opportunity_kind = snapshot.opportunity_kind
            copy.opportunity_ref_id = snapshot.opportunity_ref_id
            copy.opportunity_title = snapshot.title
            db.session.commit()
        return jsonify({
            "success": True,
            "document": copy.to_dict(include_content=True),
            "metadata": copy.get_metadata(),
        }), 201

    optimization_session_id = _optional_int(
        data.get("optimization_session_id"), "optimization_session_id", minimum=1
    )
    if optimization_session_id is not None:
        session = get_owned_session(user_id, optimization_session_id)
        document_type = "RESUME"
        content = session.get_working_content()
        base_title = session.document.title if session.document else "Resume"
        title = data.get("title") or f"{base_title} — Optimized"
        source_type = "OPTIMIZED"
        template_key = data.get("template_key") or (
            session.document.template_key if session.document else None
        )
        metadata = {
            "optimization_session_id": session.id,
            "source_document_id": session.document_id,
            "before_score": round(float(session.before_score or 0), 1),
            "after_score": round(float(session.after_score or 0), 1),
            "original_preserved": True,
        }
        snapshot = session.job_snapshot or snapshot
        document = create_document(
            user_id,
            document_type=document_type,
            title=title,
            content=content,
            source_type=source_type,
            template_key=template_key,
            accent_color=data.get("accent_color"),
            job_snapshot=snapshot,
            opportunity_kind=(snapshot.opportunity_kind if snapshot else data.get("opportunity_kind")),
            opportunity_ref_id=(snapshot.opportunity_ref_id if snapshot else data.get("opportunity_ref_id")),
            opportunity_title=(snapshot.title if snapshot else data.get("opportunity_title")),
            metadata={**metadata, **(data.get("metadata") if isinstance(data.get("metadata"), dict) else {})},
            parent_document_id=session.document_id,
            change_note=data.get("change_note") or f"Created from optimization session #{session.id}",
        )
        return jsonify({
            "success": True,
            "document": document.to_dict(include_content=True),
            "metadata": document.get_metadata(),
        }), 201

    source = str(data.get("source") or data.get("source_type") or "BLANK").strip().upper()
    document_type_raw = data.get("document_type")
    source_document_id = _optional_int(data.get("source_document_id"), "source_document_id", minimum=1)
    upload_id = _optional_int(data.get("upload_id"), "upload_id", minimum=1)

    metadata: dict = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    parent_document_id = None
    template_key = data.get("template_key")
    source_type = "BUILDER"

    if source in ("IMPORT", "UPLOAD") or source_document_id is not None or upload_id is not None:
        if upload_id is not None:
            upload = get_owned_upload(user_id, upload_id)
            source_doc = get_owned_document(user_id, upload.document_id) if upload.document_id else None
            if source_doc is None:
                raise DocumentError("The uploaded document is not available.", code="UPLOAD_NOT_FOUND", status=404)
        else:
            source_doc = get_owned_document(user_id, source_document_id)
        document_type = document_type_raw or source_doc.document_type
        content = data.get("content") if data.get("content") is not None else source_doc.get_content()
        parent_document_id = source_doc.id
        template_key = template_key or source_doc.template_key
        metadata = {
            **source_doc.get_metadata(),
            **metadata,
            "imported_from_document_id": source_doc.id,
            "upload_id": upload_id or source_doc.get_metadata().get("upload_id"),
        }
        source_type = "IMPORT"
        title = data.get("title") or f"{source_doc.title} (Imported)"
    elif source == "TALENT_PASSPORT":
        document_type = document_type_raw or "RESUME"
        if str(document_type).strip().upper() not in ("RESUME", "CV"):
            raise RouteError(
                "Talent Passport import creates a resume.", code="INVALID_DOCUMENT_TYPE", status=422
            )
        built_content, passport_meta = build_resume_content_from_passport(current_user)
        content = data.get("content") if data.get("content") is not None else built_content
        metadata = {**passport_meta, **metadata}
        source_type = "TALENT_PASSPORT"
        title = data.get("title") or "Resume from Talent Passport"
    elif source in ("TAILORED",) and snapshot is not None:
        document_type = document_type_raw or "RESUME"
        content = data.get("content")
        if content is None:
            resume_id = _optional_int(data.get("resume_document_id"), "resume_document_id", minimum=1)
            if resume_id is not None:
                base = get_owned_document(user_id, resume_id)
                content = base.get_content()
                parent_document_id = base.id
                template_key = template_key or base.template_key
            else:
                content, _meta = build_resume_content_from_passport(current_user)
        source_type = "TAILORED"
        title = data.get("title") or (
            f"{snapshot.title} — Tailored Resume" if snapshot.title else "Tailored Resume"
        )
    else:
        document_type = document_type_raw or "RESUME"
        content = data.get("content")
        if content is None:
            is_cover = str(document_type).strip().upper() in ("COVER_LETTER", "COVERLETTER", "LETTER")
            content = _blank_cover_letter_content(current_user) if is_cover else _blank_resume_content(current_user)
        source_type = str(data.get("source_type") or "BUILDER").upper()[:30]
        title = data.get("title")

    document = create_document(
        user_id,
        document_type=document_type,
        title=title,
        content=content,
        source_type=source_type,
        template_key=template_key,
        accent_color=data.get("accent_color"),
        job_snapshot=snapshot,
        opportunity_kind=(snapshot.opportunity_kind if snapshot else data.get("opportunity_kind")),
        opportunity_ref_id=(snapshot.opportunity_ref_id if snapshot else data.get("opportunity_ref_id")),
        opportunity_title=(snapshot.title if snapshot else data.get("opportunity_title")),
        metadata=metadata,
        parent_document_id=parent_document_id or _optional_int(data.get("parent_document_id"), "parent_document_id", minimum=1),
        change_note=data.get("change_note") or f"Created ({source_type})",
    )
    _sync_default_context(user_id, resume_document_id=document.id if document.document_type == "RESUME" else None)
    return jsonify({
        "success": True,
        "document": document.to_dict(include_content=True),
        "metadata": document.get_metadata(),
    }), 201


@resume_intelligence_bp.route("/documents", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def document_list(current_user):
    document_type = request.args.get("document_type") or request.args.get("type") or None
    rows = list_documents(
        current_user.id,
        document_type=document_type,
        include_deleted=_as_bool(request.args.get("include_deleted"), False),
        include_archived=_as_bool(request.args.get("include_archived"), True),
        q=request.args.get("q") or None,
        job_snapshot_id=_arg_int("job_snapshot_id", minimum=1),
        status=request.args.get("status") or None,
    )
    opp_kind = (request.args.get("opportunity_kind") or "").strip().lower()
    opp_ref = _arg_int("opportunity_ref_id", minimum=1)
    if opp_kind:
        rows = [row for row in rows if (row.opportunity_kind or "").lower() == opp_kind]
    if opp_ref is not None:
        rows = [row for row in rows if row.opportunity_ref_id == opp_ref]
    items = [row.to_summary() for row in rows]
    return jsonify({"success": True, "documents": items, "total": len(items)})


@resume_intelligence_bp.route("/documents/<int:document_id>", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def document_detail(current_user, document_id: int):
    document = get_owned_document(current_user.id, document_id)
    versions = list_versions(document)
    payload = {
        "success": True,
        "document": document.to_dict(include_content=True),
        "versions": [item.to_dict(include_content=False) for item in versions],
        "ats": ats_check_document(document),
        "disclaimer": _disclaimer(),
    }
    version_number = _arg_int("version", minimum=1)
    if version_number is not None:
        selected = get_version(document, version_number)
        payload["selected_version"] = selected.to_dict(include_content=True)
    if document.job_snapshot is not None:
        payload["job_snapshot"] = document.job_snapshot.to_dict(include_text=False)
    return jsonify(payload)


def _apply_document_attributes(document, data: dict, *, allow_content: bool = False):
    kwargs: dict = {}
    if "title" in data and data.get("title") is not None:
        kwargs["title"] = data.get("title")
    if "status" in data and data.get("status") is not None:
        kwargs["status"] = data.get("status")
    if "template_key" in data and data.get("template_key") is not None:
        kwargs["template_key"] = data.get("template_key")
    if "accent_color" in data and data.get("accent_color") is not None:
        kwargs["accent_color"] = data.get("accent_color")
    if isinstance(data.get("metadata"), dict):
        kwargs["metadata_updates"] = data.get("metadata")
    if _as_bool(data.get("clear_job_snapshot"), False):
        kwargs["clear_job_snapshot"] = True
    elif data.get("job_snapshot_id") is not None:
        snapshot = get_owned_snapshot(document.user_id, _to_int(data.get("job_snapshot_id"), "job_snapshot_id", minimum=1))
        kwargs["job_snapshot"] = snapshot
    if kwargs:
        document = update_document_attributes(document, **kwargs)
        if "job_snapshot" in kwargs:
            snapshot = kwargs["job_snapshot"]
            document.opportunity_kind = snapshot.opportunity_kind
            document.opportunity_ref_id = snapshot.opportunity_ref_id
            document.opportunity_title = snapshot.title
            db.session.commit()
    elif allow_content is False:
        raise RouteError("Nothing to update.", code="NOTHING_TO_UPDATE", status=422)
    return document


@resume_intelligence_bp.route("/documents/<int:document_id>", methods=["PUT"])
@token_required
@role_required("job_seeker", "admin")
def document_update(current_user, document_id: int):
    document = get_owned_document(current_user.id, document_id)
    data = _body()
    content = data.get("content")
    has_attrs = any(
        key in data
        for key in ("title", "status", "template_key", "accent_color", "metadata", "job_snapshot_id", "clear_job_snapshot")
    )
    if content is None and not has_attrs:
        raise RouteError("Nothing to update.", code="NOTHING_TO_UPDATE", status=422)
    save_version_now = _as_bool(data.get("save_version"), False)
    note = data.get("change_note") or data.get("note")
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else None

    if content is not None:
        if document.document_type == "COVER_LETTER":
            update_cover_letter_content(
                current_user,
                document.id,
                content,
                note=note,
                save_version_now=save_version_now,
            )
        else:
            if not isinstance(content, dict):
                raise RouteError("Content must be a resume content object.", code="INVALID_CONTENT", status=422)
            update_document_content(
                document,
                content,
                user_id=current_user.id,
                change_source=str(data.get("change_source") or "EDIT")[:40],
                change_note=note,
                save_version_now=save_version_now,
                metadata_updates=metadata,
            )
        document = get_owned_document(current_user.id, document_id)
        if metadata is not None and document.document_type == "COVER_LETTER":
            document = update_document_attributes(document, metadata_updates=metadata)
        if has_attrs:
            document = _apply_document_attributes(document, {k: v for k, v in data.items() if k != "metadata"})
    else:
        document = _apply_document_attributes(document, data)
    document = get_owned_document(current_user.id, document_id)
    versions = list_versions(document)
    return jsonify({
        "success": True,
        "document": document.to_dict(include_content=True),
        "versions": [item.to_dict(include_content=False) for item in versions],
        "ats": ats_check_document(document),
    })


@resume_intelligence_bp.route("/documents/<int:document_id>", methods=["PATCH"])
@token_required
@role_required("job_seeker", "admin")
def document_patch(current_user, document_id: int):
    document = get_owned_document(current_user.id, document_id)
    data = _body()
    if data.get("content") is not None:
        raise RouteError(
            "PATCH updates metadata only; use PUT /documents/<id> to save content.",
            code="CONTENT_NOT_ALLOWED",
            status=422,
        )
    document = _apply_document_attributes(document, data)
    return jsonify({
        "success": True,
        "document": document.to_dict(include_content=True),
    })


@resume_intelligence_bp.route("/documents/<int:document_id>/duplicate", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
def document_duplicate(current_user, document_id: int):
    document = get_owned_document(current_user.id, document_id)
    data = _body()
    copy = duplicate_document(
        document,
        user_id=current_user.id,
        title=data.get("title") or None,
        change_note=data.get("change_note") or f"Duplicated from document #{document.id}",
    )
    snapshot_id = _optional_int(data.get("job_snapshot_id"), "job_snapshot_id", minimum=1)
    if snapshot_id is not None:
        snapshot = get_owned_snapshot(current_user.id, snapshot_id)
        copy.job_snapshot_id = snapshot.id
        copy.opportunity_kind = snapshot.opportunity_kind
        copy.opportunity_ref_id = snapshot.opportunity_ref_id
        copy.opportunity_title = snapshot.title
        db.session.commit()
    return jsonify({"success": True, "document": copy.to_dict(include_content=True)}), 201


@resume_intelligence_bp.route("/documents/<int:document_id>/versions", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def document_versions(current_user, document_id: int):
    document = get_owned_document(current_user.id, document_id)
    versions = list_versions(document)
    return jsonify({
        "success": True,
        "document_id": document.id,
        "current_version_number": document.current_version_number,
        "versions": [item.to_dict(include_content=False) for item in versions],
    })


@resume_intelligence_bp.route("/documents/<int:document_id>/versions/<int:version_number>", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def document_version_detail(current_user, document_id: int, version_number: int):
    document = get_owned_document(current_user.id, document_id)
    version = get_version(document, version_number)
    return jsonify({"success": True, "version": version.to_dict(include_content=True)})


@resume_intelligence_bp.route("/documents/<int:document_id>/versions", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
def document_version_save(current_user, document_id: int):
    document = get_owned_document(current_user.id, document_id)
    data = _body()
    content = data.get("content")
    if content is not None:
        if not isinstance(content, dict):
            raise RouteError("Content must be an object.", code="INVALID_CONTENT", status=422)
        update_document_content(
            document,
            content,
            user_id=current_user.id,
            change_source=str(data.get("change_source") or "SAVE")[:40],
            change_note=data.get("note"),
            save_version_now=False,
        )
    document = get_owned_document(current_user.id, document_id)
    version = save_version(
        document,
        user_id=current_user.id,
        change_source=str(data.get("change_source") or "SAVE")[:40],
        change_note=data.get("note") or "Saved version",
    )
    return jsonify({
        "success": True,
        "version": version.to_dict(include_content=True),
        "document": document.to_dict(include_content=True),
    }), 201


@resume_intelligence_bp.route(
    "/documents/<int:document_id>/versions/<int:version_number>/restore", methods=["POST"]
)
@token_required
@role_required("job_seeker", "admin")
def document_version_restore(current_user, document_id: int, version_number: int):
    document = get_owned_document(current_user.id, document_id)
    document, new_version = restore_version(document, version_number, user_id=current_user.id)
    return jsonify({
        "success": True,
        "document": document.to_dict(include_content=True),
        "version": new_version.to_dict(include_content=True),
        "restored_from": version_number,
    })


@resume_intelligence_bp.route("/documents/<int:document_id>", methods=["DELETE"])
@token_required
@role_required("job_seeker", "admin")
def document_delete(current_user, document_id: int):
    document = get_owned_document(current_user.id, document_id)
    document = soft_delete_document(document)
    return jsonify({
        "success": True,
        "deleted": True,
        "document": document.to_summary(),
        "message": "Document moved to trash. It can be restored from the workspace.",
    })


@resume_intelligence_bp.route("/documents/<int:document_id>/restore", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
def document_restore(current_user, document_id: int):
    document = get_owned_document(current_user.id, document_id, include_deleted=True)
    document = restore_document(document)
    return jsonify({"success": True, "document": document.to_dict(include_content=True)})


@resume_intelligence_bp.route("/documents/<int:document_id>/export", methods=["POST", "GET"])
@token_required
@role_required("job_seeker", "admin")
def document_export(current_user, document_id: int):
    document = get_owned_document(current_user.id, document_id)
    fmt = (request.args.get("format") or "").strip().lower()
    if not fmt:
        data = _body()
        fmt = str(data.get("format") or "pdf").strip().lower()
    rendered = export_document(document, fmt)
    response = send_file(
        io.BytesIO(rendered.payload),
        mimetype=rendered.content_type,
        as_attachment=True,
        download_name=rendered.filename,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response


@resume_intelligence_bp.route("/documents/<int:document_id>/ats-check", methods=["POST", "GET"])
@token_required
@role_required("job_seeker", "admin")
def document_ats_check(current_user, document_id: int):
    document = get_owned_document(current_user.id, document_id)
    result = ats_check_document(document)
    return jsonify({
        "success": True,
        "ats": result,
        "document_id": document.id,
        "quota_consumed": False,
        "disclaimer": _disclaimer(),
    })


# ---------------------------------------------------------------------------
# Cover letters
# ---------------------------------------------------------------------------
@resume_intelligence_bp.route("/cover-letters", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def cover_letter_list(current_user):
    rows = list_documents(
        current_user.id,
        document_type="COVER_LETTER",
        include_deleted=_as_bool(request.args.get("include_deleted"), False),
    )
    items = [row.to_summary() for row in rows]
    return jsonify({"success": True, "cover_letters": items, "documents": items, "total": len(items)})


@resume_intelligence_bp.route("/cover-letters/<int:document_id>", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def cover_letter_detail(current_user, document_id: int):
    document = get_owned_cover_letter(current_user.id, document_id)
    versions = list_versions(document)
    return jsonify({
        "success": True,
        "document": document.to_dict(include_content=True),
        "versions": [item.to_dict(include_content=False) for item in versions],
        "ats": ats_check_document(document),
        "disclaimer": _disclaimer(),
    })


@resume_intelligence_bp.route("/cover-letters", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
@ri_limiter.limit("20 per hour")
def cover_letter_create(current_user):
    data = _body()
    user_id = current_user.id
    snapshot_id = _optional_int(data.get("job_snapshot_id"), "job_snapshot_id", minimum=1)
    opportunity_kind = data.get("opportunity_kind")
    opportunity_ref_id = _optional_int(data.get("opportunity_ref_id"), "opportunity_ref_id", minimum=1)
    if snapshot_id is None and opportunity_kind and opportunity_ref_id is not None:
        snapshot, _created = create_opportunity_snapshot(
            user_id,
            opportunity_kind=str(opportunity_kind).lower(),
            opportunity_ref_id=opportunity_ref_id,
        )
        snapshot_id = snapshot.id
    tone = str(data.get("tone") or "professional").strip().lower()
    created = create_cover_letter(
        current_user,
        title=data.get("title"),
        resume_document_id=_optional_int(data.get("resume_document_id"), "resume_document_id", minimum=1),
        optimization_session_id=_optional_int(
            data.get("optimization_session_id"), "optimization_session_id", minimum=1
        ),
        job_snapshot_id=snapshot_id,
        company=data.get("company"),
        role=data.get("role"),
        hiring_manager=data.get("hiring_manager"),
        motivation=data.get("motivation"),
        tone=tone,
        template_key=data.get("template_key"),
        use_ai=_as_bool(data.get("use_ai", True), True),
    )
    snapshot = get_owned_snapshot(user_id, snapshot_id) if snapshot_id is not None else None
    sources = (created.get("metadata") or {}).get("sources") or {}
    _sync_default_context(
        user_id,
        cover_letter_document_id=created["document"]["id"],
        job_snapshot_id=snapshot_id,
        resume_document_id=sources.get("resume_document_id"),
        optimization_session_id=sources.get("optimization_session_id"),
        opportunity_kind=snapshot.opportunity_kind if snapshot else None,
        opportunity_ref_id=snapshot.opportunity_ref_id if snapshot else None,
    )
    return jsonify({"success": True, **created}), 201


@resume_intelligence_bp.route("/cover-letters/<int:document_id>/rewrite", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
@ri_limiter.limit("60 per hour")
def cover_letter_rewrite(current_user, document_id: int):
    data = _body()
    action = str(data.get("action") or "").strip().lower()
    if not action:
        raise RouteError("An action is required.", code="ACTION_REQUIRED", status=422)
    paragraph_index = data.get("paragraph_index")
    if paragraph_index is not None and paragraph_index != "":
        paragraph_index = _to_int(paragraph_index, "paragraph_index", minimum=0)
    else:
        paragraph_index = None
    result = revise_cover_letter(
        current_user,
        document_id,
        action=action,
        apply=_as_bool(data.get("apply", True), True),
        tone=data.get("tone"),
        paragraph_index=paragraph_index,
        instruction=data.get("instruction"),
        use_ai=_as_bool(data.get("use_ai", True), True),
    )
    if result.get("applied"):
        _sync_default_context(current_user.id, cover_letter_document_id=document_id)
    return jsonify({"success": True, **result})


@resume_intelligence_bp.route("/cover-letters/<int:document_id>/save", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
def cover_letter_save(current_user, document_id: int):
    data = _body()
    result = save_cover_letter(current_user, document_id, note=data.get("note"))
    _sync_default_context(current_user.id, cover_letter_document_id=document_id)
    return jsonify({"success": True, **result}), 201


@resume_intelligence_bp.route("/cover-letters/<int:document_id>", methods=["PUT"])
@token_required
@role_required("job_seeker", "admin")
def cover_letter_update(current_user, document_id: int):
    get_owned_cover_letter(current_user.id, document_id)
    data = _body()
    content = data.get("content")
    has_attrs = any(
        key in data
        for key in ("title", "status", "template_key", "accent_color", "metadata", "job_snapshot_id", "clear_job_snapshot")
    )
    if content is None and not has_attrs:
        raise RouteError("Content or document attributes are required.", code="NOTHING_TO_UPDATE", status=422)
    if content is not None and not isinstance(content, dict):
        raise RouteError("Content must be a cover letter content object.", code="INVALID_CONTENT", status=422)
    result = None
    if content is not None:
        result = update_cover_letter_content(
            current_user,
            document_id,
            content,
            note=data.get("note") or data.get("change_note"),
            save_version_now=_as_bool(data.get("save_version"), True),
        )
    document = get_owned_cover_letter(current_user.id, document_id)
    attrs = {k: v for k, v in data.items() if k not in ("content", "note", "change_note", "save_version")}
    if any(key in attrs for key in ("title", "status", "template_key", "accent_color", "metadata", "job_snapshot_id", "clear_job_snapshot")):
        document = _apply_document_attributes(document, attrs)
    document = get_owned_cover_letter(current_user.id, document_id)
    versions = list_versions(document)
    payload = {
        "success": True,
        "document": document.to_dict(include_content=True),
        "versions": [item.to_dict(include_content=False) for item in versions],
        "ats": ats_check_document(document),
    }
    if result and result.get("version") is not None:
        payload["version"] = result["version"]
    return jsonify(payload)


# ---------------------------------------------------------------------------
# Workspace, agent bridge and usage
# ---------------------------------------------------------------------------
@resume_intelligence_bp.route("/workspace/summary", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def workspace_summary(current_user):
    return jsonify({"success": True, **ResumeAgentService.workspace_summary(current_user.id)})


@resume_intelligence_bp.route("/agent/context", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def agent_context_get(current_user):
    conversation_id = _arg_int("conversation_id", default=0, minimum=0) or 0
    context = ResumeAgentService.context_payload(current_user.id, conversation_id)
    return jsonify({"success": True, "context": context})


def _validate_context_fields(user_id: int, data: dict) -> dict:
    fields: dict = {}
    if data.get("opportunity_kind") is not None:
        kind = str(data.get("opportunity_kind") or "").strip().lower()
        if kind and kind not in ("job", "scholarship"):
            raise RouteError("opportunity_kind must be job or scholarship.", code="INVALID_FIELD", status=422)
        fields["opportunity_kind"] = kind or None
    for key, min_value in (
        ("opportunity_ref_id", 1),
        ("job_snapshot_id", 1),
        ("resume_document_id", 1),
        ("match_report_id", 1),
        ("optimization_session_id", 1),
        ("cover_letter_document_id", 1),
        ("resume_version_number", 0),
    ):
        if data.get(key) is not None:
            fields[key] = _optional_int(data.get(key), key, minimum=min_value)
    if fields.get("resume_document_id") is not None:
        document = get_owned_document(user_id, fields["resume_document_id"])
        if document.document_type != "RESUME":
            raise RouteError("resume_document_id must be a resume.", code="INVALID_DOCUMENT_TYPE", status=422)
    if fields.get("cover_letter_document_id") is not None:
        get_owned_cover_letter(user_id, fields["cover_letter_document_id"])
    if fields.get("job_snapshot_id") is not None:
        get_owned_snapshot(user_id, fields["job_snapshot_id"])
    if fields.get("match_report_id") is not None:
        get_owned_report(user_id, fields["match_report_id"])
    if fields.get("optimization_session_id") is not None:
        get_owned_session(user_id, fields["optimization_session_id"])
    return fields


@resume_intelligence_bp.route("/agent/context", methods=["PUT"])
@token_required
@role_required("job_seeker", "admin")
def agent_context_put(current_user):
    data = _body()
    conversation_id = _optional_int(data.get("conversation_id"), "conversation_id", minimum=0) or 0
    conversation = None
    if conversation_id > 0:
        conversation = Conversation.query.filter_by(
            id=conversation_id, user_id=current_user.id
        ).first()
        if conversation is None:
            raise RouteError("Conversation not found.", code="CONVERSATION_NOT_FOUND", status=404)
    fields = _validate_context_fields(current_user.id, data)
    accepted = data.get("accepted_recommendations")
    if accepted is not None and not isinstance(accepted, list):
        raise RouteError("accepted_recommendations must be a list.", code="INVALID_FIELD", status=422)
    working_updates = data.get("working_payload") if isinstance(data.get("working_payload"), dict) else None
    context = ResumeAgentService.update_context(
        current_user.id,
        conversation_id,
        conversation=conversation,
        accepted_recommendations=accepted,
        working_payload_updates=working_updates,
        **fields,
    )
    return jsonify({"success": True, "context": context.to_dict()})


@resume_intelligence_bp.route("/agent/command", methods=["POST"])
@token_required
@role_required("job_seeker", "admin")
@ri_limiter.limit("30 per hour")
def agent_command(current_user):
    data = _body()
    command = str(
        data.get("command") or data.get("message") or data.get("text") or ""
    ).strip()
    if not command:
        raise RouteError("command is required.", code="COMMAND_REQUIRED", status=422)
    conversation_id = _optional_int(data.get("conversation_id"), "conversation_id", minimum=1)
    if conversation_id is not None:
        conversation = Conversation.query.filter_by(
            id=conversation_id, user_id=current_user.id
        ).first()
        if conversation is None:
            raise RouteError("Conversation not found.", code="CONVERSATION_NOT_FOUND", status=404)
    else:
        from src.services.agent_service import create_conversation

        conversation = create_conversation(current_user, title="Resume Intelligence", context={})
    if isinstance(data.get("context"), dict) and data["context"]:
        try:
            import json as _json

            existing = _json.loads(conversation.context) if conversation.context else {}
            if not isinstance(existing, dict):
                existing = {}
        except (TypeError, ValueError):
            existing = {}
        existing.update(data["context"])
        conversation.context = json_dump(existing)
        db.session.commit()
    from src.services.agent_service import handle_message

    result = handle_message(current_user, conversation, command)
    return jsonify({
        "success": True,
        "conversation_id": conversation.id,
        "intent": (result.get("message") or {}).get("payload", {}).get("intent"),
        **result,
    })


@resume_intelligence_bp.route("/usage", methods=["GET"])
@token_required
@role_required("job_seeker", "admin")
def usage(current_user):
    return jsonify({"success": True, **ResumeUsageService.summary(current_user.id)})
