"""Match report service: deterministic scoring, persistence and quotas."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from src.config.resume_intelligence import RI_DISCLAIMER, RI_ENGINE_VERSION
from src.models.resume_intelligence import ResumeDocument, ResumeJobSnapshot, ResumeMatchReport
from src.models.user import db

from .documents import DocumentError, get_owned_document, plain_text_for
from .job_sources import get_owned_snapshot
from .parser import content_to_plain_text, normalize_resume_content
from .scoring import ScoringConfigError, analyze
from .usage import ResumeEntitlementError, ResumeUsageService


class MatchReportError(RuntimeError):
    def __init__(self, message: str, *, code: str = "MATCH_ERROR", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


def _builder_ats_diagnostics() -> dict:
    # Builder documents render from structured single-column templates with no
    # tables or images, so these layout facts are structural rather than
    # guessed.
    return {
        "file_type": "builder",
        "multi_column": False,
        "tables": 0,
        "images": 0,
        "text_boxes": False,
        "header_footer_contact": False,
    }


def ats_diagnostics_for_document(document: ResumeDocument) -> dict:
    meta = document.get_metadata()
    diagnostics = meta.get("diagnostics")
    if isinstance(diagnostics, dict) and diagnostics:
        return diagnostics
    return _builder_ats_diagnostics()


def _run_engine(
    *,
    resume_text: str,
    resume_content: Optional[dict],
    job_text: str,
    job_requirements: Optional[dict],
    ats_diagnostics: Optional[dict],
    weights: Optional[dict],
    exclude_keywords: Optional[Iterable[str]],
    metadata: Optional[dict] = None,
    title_hint: Optional[str] = None,
) -> dict:
    options: Dict[str, Any] = {}
    if metadata:
        options["job_metadata"] = metadata
    if title_hint:
        options["title_hint"] = title_hint
    try:
        report = analyze(
            resume_text,
            job_text,
            job_requirements=job_requirements,
            resume_content=resume_content,
            weights=weights,
            exclude_keywords=exclude_keywords,
            ats_diagnostics=ats_diagnostics,
            options=options,
        )
    except ScoringConfigError as exc:
        raise MatchReportError(str(exc), code="INVALID_SCORING_CONFIG", status=422) from exc
    report["disclaimer"] = RI_DISCLAIMER
    report["engine_version"] = RI_ENGINE_VERSION
    return report


def analyze_pair(
    document: ResumeDocument,
    snapshot: ResumeJobSnapshot,
    *,
    weights: Optional[dict] = None,
    exclude_keywords: Optional[Iterable[str]] = None,
) -> dict:
    if document.document_type != "RESUME":
        raise MatchReportError("Only resume documents can be matched against a job.", code="INVALID_DOCUMENT_TYPE", status=422)
    content = document.get_content()
    resume_text = document.plain_text or plain_text_for("RESUME", content)
    job_text = snapshot.cleaned_text or snapshot.raw_text or ""
    parsed = snapshot.get_parsed() or None
    metadata = {
        "title": snapshot.title or "",
        "company": snapshot.company or "",
        "location": snapshot.location or "",
    }
    return _run_engine(
        resume_text=resume_text,
        resume_content=content,
        job_text=job_text,
        job_requirements=parsed,
        ats_diagnostics=ats_diagnostics_for_document(document),
        weights=weights,
        exclude_keywords=exclude_keywords,
        metadata=metadata,
        title_hint=snapshot.title or None,
    )


def _report_summary(report: dict) -> dict:
    return {
        "overall": report["score"]["overall"],
        "band": report["score"]["band"],
        "band_label": report["score"]["band_label"],
        "categories": {
            key: {
                "score": payload.get("score"),
                "effective_weight": payload.get("effective_weight"),
                "weighted_points": payload.get("weighted_points"),
                "status": payload.get("status"),
                "applicable": payload.get("applicable"),
            }
            for key, payload in report["categories"].items()
        },
        "matched_count": len(report["keywords"]["matched"]),
        "partial_count": len(report["keywords"]["partial"]),
        "missing_count": len(report["keywords"]["missing"]),
        "ats_score": report["ats"].get("score"),
        "disclaimer": report.get("disclaimer") or RI_DISCLAIMER,
    }


def create_match_report(
    user_id: int,
    *,
    document_id: int,
    job_snapshot_id: int,
    weights: Optional[dict] = None,
    exclude_keywords: Optional[Iterable[str]] = None,
    consume_quota: bool = True,
) -> tuple:
    document = get_owned_document(user_id, document_id)
    snapshot = get_owned_snapshot(user_id, job_snapshot_id)
    if snapshot.requires_review:
        raise MatchReportError(
            "Review and confirm the extracted job description before running the match.",
            code="JOB_REVIEW_REQUIRED", status=409,
        )
    if consume_quota:
        # Pre-check without consuming so invalid weights don't burn quota.
        ResumeUsageService.check(user_id, "match_report", consume=False)
    report = analyze_pair(document, snapshot, weights=weights, exclude_keywords=exclude_keywords)
    consumed = False
    if consume_quota:
        ResumeUsageService.check(user_id, "match_report", consume=True)
        consumed = True
    try:
        category_scores = {
            key: {
                "score": payload.get("score"),
                "effective_weight": payload.get("effective_weight"),
                "weighted_points": payload.get("weighted_points"),
                "status": payload.get("status"),
                "label": payload.get("label"),
            }
            for key, payload in report["categories"].items()
        }
        row = ResumeMatchReport(
            user_id=user_id,
            document_id=document.id,
            document_version_number=int(document.current_version_number or 0),
            job_snapshot_id=snapshot.id,
            overall_score=float(report["score"]["overall"]),
            band=str(report["score"]["band"]),
            weights_json=json.dumps(report["weights"], ensure_ascii=False),
            category_scores_json=json.dumps(category_scores, ensure_ascii=False),
            report_json=json.dumps(report, ensure_ascii=False, default=str),
            engine_version=RI_ENGINE_VERSION,
            duration_ms=int((report.get("meta") or {}).get("duration_ms") or 0),
        )
        db.session.add(row)
        db.session.commit()
    except Exception:
        db.session.rollback()
        if consumed:
            ResumeUsageService.refund(user_id, "match_report")
        raise
    return row, report


def preview_match_report(
    user_id: int,
    *,
    document_id: Optional[int] = None,
    content: Optional[Any] = None,
    job_snapshot_id: Optional[int] = None,
    job_text: Optional[str] = None,
    job_title: Optional[str] = None,
    weights: Optional[dict] = None,
    exclude_keywords: Optional[Iterable[str]] = None,
) -> dict:
    """Ephemeral deterministic recalculation (never persists or consumes quota)."""
    ats_diagnostics = None
    resume_content = None
    resume_text = ""
    if content is not None:
        resume_content = normalize_resume_content(content)
        resume_text = content_to_plain_text("RESUME", resume_content)
        ats_diagnostics = _builder_ats_diagnostics()
    elif document_id is not None:
        document = get_owned_document(user_id, document_id)
        if document.document_type != "RESUME":
            raise MatchReportError("Only resume documents can be matched against a job.", code="INVALID_DOCUMENT_TYPE", status=422)
        resume_content = document.get_content()
        resume_text = document.plain_text or content_to_plain_text("RESUME", resume_content)
        ats_diagnostics = ats_diagnostics_for_document(document)
    else:
        raise MatchReportError("Provide a resume document or resume content.", code="RESUME_REQUIRED", status=422)

    job_requirements = None
    metadata = {}
    resolved_title = job_title
    cleaned_job = ""
    if job_snapshot_id is not None:
        snapshot = get_owned_snapshot(user_id, job_snapshot_id)
        if snapshot.requires_review:
            raise MatchReportError(
                "Review and confirm the extracted job description before running the match.",
                code="JOB_REVIEW_REQUIRED", status=409,
            )
        cleaned_job = snapshot.cleaned_text or snapshot.raw_text or ""
        job_requirements = snapshot.get_parsed() or None
        metadata = {"title": snapshot.title or "", "company": snapshot.company or "", "location": snapshot.location or ""}
        resolved_title = job_title or snapshot.title
    elif job_text is not None:
        cleaned_job = str(job_text or "").strip()
        if len(cleaned_job.split()) < 8:
            raise MatchReportError("The job description is too short to analyse.", code="JOB_TEXT_TOO_SHORT", status=422)
    else:
        raise MatchReportError("Provide a job snapshot or job text.", code="JOB_REQUIRED", status=422)

    report = _run_engine(
        resume_text=resume_text,
        resume_content=resume_content,
        job_text=cleaned_job,
        job_requirements=job_requirements,
        ats_diagnostics=ats_diagnostics,
        weights=weights,
        exclude_keywords=exclude_keywords,
        metadata=metadata,
        title_hint=resolved_title or None,
    )
    return {
        "report": report,
        "summary": _report_summary(report),
        "quota_consumed": False,
    }


def list_reports(
    user_id: int,
    *,
    document_id: Optional[int] = None,
    job_snapshot_id: Optional[int] = None,
    limit: int = 50,
) -> List[ResumeMatchReport]:
    query = ResumeMatchReport.query.filter_by(user_id=user_id)
    if document_id is not None:
        query = query.filter(ResumeMatchReport.document_id == document_id)
    if job_snapshot_id is not None:
        query = query.filter(ResumeMatchReport.job_snapshot_id == job_snapshot_id)
    return (
        query.order_by(ResumeMatchReport.created_at.desc(), ResumeMatchReport.id.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )


def get_owned_report(user_id: int, report_id: int) -> ResumeMatchReport:
    report = ResumeMatchReport.query.filter_by(id=report_id, user_id=user_id).first()
    if not report:
        raise MatchReportError("Match report not found.", code="REPORT_NOT_FOUND", status=404)
    return report


def report_payload(report: ResumeMatchReport, *, include_report: bool = True) -> dict:
    data = report.to_dict(include_report=include_report)
    data["disclaimer"] = RI_DISCLAIMER
    data["engine_version"] = report.engine_version or RI_ENGINE_VERSION
    if include_report:
        data["summary"] = _report_summary(report.get_report())
    return data


def delete_report(user_id: int, report_id: int) -> None:
    report = get_owned_report(user_id, report_id)
    db.session.delete(report)
    db.session.commit()
