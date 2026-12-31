"""Document workspace for Resume Intelligence.

Every document is owned by one user, starts with an immutable version 1 and
is never silently overwritten: edits update the working copy, explicit saves
and restores create new versions, and optimization creates a separate
document instead of mutating the original.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from src.config.resume_intelligence import (
    RI_BUILDER_TEMPLATES,
    RI_SECTION_DEFAULT_TITLES,
    RI_SECTION_TYPES,
)
from src.models.resume_intelligence import (
    ResumeDocument,
    ResumeDocumentVersion,
    ResumeUpload,
)
from src.models.user import db
from src.services.career_agent.document_extraction import PrivateCareerFileStore
from src.services.career_agent.export import CareerDocumentRenderer, CareerDocumentRenderError
from src.services.career_agent.templates import (
    get_template,
    is_valid_template,
    template_default_accent,
)

from .parser import (
    ResumeIntelligenceParser,
    ResumeParseError,
    content_to_plain_text,
    new_id,
    normalize_cover_letter_content,
    normalize_resume_content,
)
from .scoring import analyze_ats
from .text import clean_inline

DOCUMENT_TYPES = ("RESUME", "COVER_LETTER")
EXPORT_FORMATS = ("pdf", "docx", "txt")
MAX_TITLE_LENGTH = 255


class DocumentError(RuntimeError):
    def __init__(self, message: str, *, code: str = "DOCUMENT_ERROR", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


def _user_id(user_or_id: Any) -> int:
    return int(getattr(user_or_id, "id", user_or_id))


def normalize_document_type(value: Any, *, allow_cv: bool = True) -> str:
    text = str(value or "").strip().upper().replace("-", "_").replace(" ", "_")
    if text in ("CV", "RESUME", "RÉSUMÉ") and allow_cv:
        return "RESUME"
    if text in ("COVER_LETTER", "COVERLETTER", "LETTER"):
        return "COVER_LETTER"
    raise DocumentError("Document type must be RESUME or COVER_LETTER.", code="INVALID_DOCUMENT_TYPE", status=422)


def _clean_title(title: Any, fallback: str) -> str:
    cleaned = clean_inline(title, max_length=MAX_TITLE_LENGTH)
    return cleaned or fallback


def normalize_content(document_type: str, raw: Any) -> dict:
    if document_type == "COVER_LETTER":
        return normalize_cover_letter_content(raw)
    return normalize_resume_content(raw)


def plain_text_for(document_type: str, content: dict) -> str:
    return content_to_plain_text(document_type, content)


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------
def _builder_entry(key: str) -> Optional[dict]:
    for item in RI_BUILDER_TEMPLATES:
        if item["key"] == key:
            return item
    return None


def resolve_template(value: Any = None, *, default_builder: str = "modern") -> Dict[str, Any]:
    """Resolve a builder template key or registry template key.

    Returns a dict with ``builder_key``, ``label``, ``template_key`` (the
    registry key used for rendering), ``accent_color`` and ``grayscale``.
    """
    raw = str(value or "").strip()
    entry = _builder_entry(raw)
    if entry is None and raw:
        for item in RI_BUILDER_TEMPLATES:
            if item["template_key"] == raw:
                entry = item
                break
    if entry is None and raw and is_valid_template(raw):
        # A registered Career Studio template that is not one of the five
        # builder presets: still safe to render, keep its registry key.
        design = get_template(raw)
        return {
            "builder_key": raw,
            "label": design.label,
            "template_key": design.key,
            "accent_color": design.default_accent,
            "grayscale": bool(design.grayscale),
            "description": design.description,
        }
    if entry is None:
        entry = _builder_entry(default_builder) or RI_BUILDER_TEMPLATES[0]
        if raw and not _builder_entry(default_builder):
            # Unknown explicit value should be a validation error rather than
            # silently switching the design.
            raise DocumentError("Unknown template.", code="INVALID_TEMPLATE", status=422)
    template_key = entry["template_key"]
    accent = template_default_accent(template_key) or "#0F766E"
    return {
        "builder_key": entry["key"],
        "label": entry["label"],
        "template_key": template_key,
        "accent_color": accent,
        "grayscale": bool(entry.get("grayscale")),
        "description": entry["description"],
    }


def builder_templates_payload() -> List[dict]:
    payload = []
    for entry in RI_BUILDER_TEMPLATES:
        design = get_template(entry["template_key"])
        payload.append({
            "key": entry["key"],
            "label": entry["label"],
            "template_key": entry["template_key"],
            "description": entry["description"],
            "grayscale": bool(entry.get("grayscale")),
            "accent_color": template_default_accent(entry["template_key"]),
            "registry_label": design.label,
            "ats_friendly": True,
            "single_column": True,
        })
    return payload


def document_settings(document: ResumeDocument) -> Dict[str, Any]:
    return {
        "template_key": document.template_key or "modern_professional",
        "accent_color": document.accent_color or template_default_accent(document.template_key),
        "document_mode": "ats_safe",
    }


# ---------------------------------------------------------------------------
# Ownership + queries
# ---------------------------------------------------------------------------
def get_owned_document(user_id: int, document_id: int, *, include_deleted: bool = False) -> ResumeDocument:
    document = ResumeDocument.query.filter_by(id=document_id, user_id=user_id).first()
    if not document:
        raise DocumentError("Document not found.", code="DOCUMENT_NOT_FOUND", status=404)
    if document.deleted_at and not include_deleted:
        raise DocumentError("Document not found.", code="DOCUMENT_NOT_FOUND", status=404)
    return document


def list_documents(
    user_id: int,
    *,
    document_type: Optional[str] = None,
    include_deleted: bool = False,
    include_archived: bool = True,
    q: Optional[str] = None,
    job_snapshot_id: Optional[int] = None,
    status: Optional[str] = None,
) -> List[ResumeDocument]:
    query = ResumeDocument.query.filter_by(user_id=user_id)
    if not include_deleted:
        query = query.filter(ResumeDocument.deleted_at.is_(None))
    if document_type:
        norm_type = normalize_document_type(document_type)
        query = query.filter(ResumeDocument.document_type == norm_type)
    if job_snapshot_id is not None:
        query = query.filter(ResumeDocument.job_snapshot_id == job_snapshot_id)
    if status:
        query = query.filter(ResumeDocument.status == str(status).upper())
    elif not include_archived and not include_deleted:
        query = query.filter(ResumeDocument.status != "ARCHIVED")
    if q:
        needle = f"%{q.strip().lower()}%"
        query = query.filter(db.func.lower(ResumeDocument.title).like(needle))
    return query.order_by(ResumeDocument.updated_at.desc(), ResumeDocument.id.desc()).all()


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------
def save_version(
    document: ResumeDocument,
    *,
    user_id: Optional[int] = None,
    change_source: str = "EDIT",
    change_note: Optional[str] = None,
    commit: bool = True,
) -> ResumeDocumentVersion:
    next_number = int(document.current_version_number or 0) + 1
    version = ResumeDocumentVersion(
        document_id=document.id,
        version_number=next_number,
        content_json=json.dumps(document.get_content(), ensure_ascii=False),
        plain_text=document.plain_text or "",
        change_source=(change_source or "EDIT")[:40],
        change_note=(change_note or "")[:500] or None,
        created_by_user_id=user_id or document.user_id,
    )
    document.current_version_number = next_number
    db.session.add(version)
    if commit:
        db.session.commit()
    return version


def list_versions(document: ResumeDocument) -> List[ResumeDocumentVersion]:
    return (
        ResumeDocumentVersion.query.filter_by(document_id=document.id)
        .order_by(ResumeDocumentVersion.version_number.desc())
        .all()
    )


def get_version(document: ResumeDocument, version_number: int) -> ResumeDocumentVersion:
    version = ResumeDocumentVersion.query.filter_by(
        document_id=document.id, version_number=version_number
    ).first()
    if not version:
        raise DocumentError("Version not found.", code="VERSION_NOT_FOUND", status=404)
    return version


# ---------------------------------------------------------------------------
# Create / update / duplicate
# ---------------------------------------------------------------------------
def _normalize_metadata(metadata: Optional[dict]) -> dict:
    if not isinstance(metadata, dict):
        return {}
    try:
        # Ensure JSON serialisable and drop private/large transient fields.
        cleaned = json.loads(json.dumps(metadata, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return {}
    for key in ("raw_text", "extracted_text"):
        cleaned.pop(key, None)
    return cleaned


def create_document(
    user: Any,
    *,
    document_type: str,
    title: Optional[str],
    content: Any,
    source_type: str = "BUILDER",
    template_key: Optional[str] = None,
    accent_color: Optional[str] = None,
    job_snapshot: Any = None,
    opportunity_kind: Optional[str] = None,
    opportunity_ref_id: Optional[int] = None,
    opportunity_title: Optional[str] = None,
    metadata: Optional[dict] = None,
    parent_document_id: Optional[int] = None,
    change_note: Optional[str] = None,
    default_builder: str = "modern",
    commit: bool = True,
) -> ResumeDocument:
    user_id = _user_id(user)
    norm_type = normalize_document_type(document_type)
    template = resolve_template(template_key, default_builder=default_builder)
    normalized = normalize_content(norm_type, content)
    fallback_title = "Untitled Resume" if norm_type == "RESUME" else "Untitled Cover Letter"
    doc_title = _clean_title(title, fallback_title)

    if job_snapshot is not None:
        job_snapshot_id = getattr(job_snapshot, "id", job_snapshot)
    else:
        job_snapshot_id = None

    meta = _normalize_metadata(metadata)
    meta.setdefault("builder_template", template["builder_key"])
    if accent_color and str(accent_color).startswith("#"):
        resolved_accent = str(accent_color)[:20]
    else:
        resolved_accent = template["accent_color"]

    document = ResumeDocument(
        user_id=user_id,
        document_type=norm_type,
        title=doc_title,
        source_type=(source_type or "BUILDER")[:30],
        status="ACTIVE",
        parent_document_id=parent_document_id,
        job_snapshot_id=job_snapshot_id,
        opportunity_kind=opportunity_kind,
        opportunity_ref_id=opportunity_ref_id,
        opportunity_title=(clean_inline(opportunity_title, max_length=400) or None),
        template_key=template["template_key"],
        accent_color=resolved_accent,
        content_json=json.dumps(normalized, ensure_ascii=False),
        plain_text=plain_text_for(norm_type, normalized),
        current_version_number=0,
        metadata_json=json.dumps(meta, ensure_ascii=False),
    )
    db.session.add(document)
    db.session.flush()
    document.current_version_number = 0
    save_version(
        document,
        user_id=user_id,
        change_source=source_type or "BUILDER",
        change_note=change_note or f"Created ({source_type or 'BUILDER'})",
        commit=False,
    )
    if commit:
        db.session.commit()
    return document


def update_document_content(
    document: ResumeDocument,
    raw_content: Any,
    *,
    user_id: Optional[int] = None,
    change_source: str = "EDIT",
    change_note: Optional[str] = None,
    save_version_now: bool = False,
    metadata_updates: Optional[dict] = None,
) -> ResumeDocument:
    normalized = normalize_content(document.document_type, raw_content)
    document.content_json = json.dumps(normalized, ensure_ascii=False)
    document.plain_text = plain_text_for(document.document_type, normalized)
    if metadata_updates:
        meta = document.get_metadata()
        meta.update(_normalize_metadata(metadata_updates))
        document.metadata_json = json.dumps(meta, ensure_ascii=False)
    if save_version_now:
        save_version(
            document,
            user_id=user_id or document.user_id,
            change_source=change_source,
            change_note=change_note or "Saved new version",
            commit=False,
        )
    db.session.commit()
    return document


def update_document_attributes(
    document: ResumeDocument,
    *,
    title: Optional[str] = None,
    status: Optional[str] = None,
    template_key: Optional[str] = None,
    accent_color: Optional[str] = None,
    job_snapshot: Any = None,
    clear_job_snapshot: bool = False,
    metadata_updates: Optional[dict] = None,
) -> ResumeDocument:
    if title is not None:
        document.title = _clean_title(title, document.title or "Untitled document")
    if status is not None:
        allowed = {"ACTIVE", "DRAFT", "ARCHIVED"}
        status_value = str(status).strip().upper()
        if status_value not in allowed:
            raise DocumentError("Status must be ACTIVE, DRAFT or ARCHIVED.", code="INVALID_STATUS", status=422)
        document.status = status_value
    if template_key is not None:
        template = resolve_template(template_key)
        document.template_key = template["template_key"]
        meta = document.get_metadata()
        meta["builder_template"] = template["builder_key"]
        document.metadata_json = json.dumps(meta, ensure_ascii=False)
        if template["grayscale"]:
            document.accent_color = template["accent_color"]
    if accent_color is not None:
        value = str(accent_color).strip()
        if not value.startswith("#") or len(value) > 20:
            raise DocumentError("Accent colour must be a hex value such as #0F766E.", code="INVALID_ACCENT", status=422)
        document.accent_color = value
    if clear_job_snapshot:
        document.job_snapshot_id = None
        document.opportunity_kind = None
        document.opportunity_ref_id = None
        document.opportunity_title = None
    elif job_snapshot is not None:
        document.job_snapshot_id = getattr(job_snapshot, "id", job_snapshot)
    if metadata_updates:
        meta = document.get_metadata()
        meta.update(_normalize_metadata(metadata_updates))
        document.metadata_json = json.dumps(meta, ensure_ascii=False)
    db.session.commit()
    return document


def duplicate_document(
    document: ResumeDocument,
    *,
    user_id: Optional[int] = None,
    title: Optional[str] = None,
    change_note: Optional[str] = None,
) -> ResumeDocument:
    owner_id = user_id or document.user_id
    metadata = document.get_metadata()
    metadata["duplicated_from"] = document.id
    metadata["duplicated_from_version"] = document.current_version_number
    metadata.pop("placeholders", None)
    copy = create_document(
        owner_id,
        document_type=document.document_type,
        title=title or f"{document.title} (Copy)",
        content=document.get_content(),
        source_type="DUPLICATE",
        template_key=document.template_key,
        accent_color=document.accent_color,
        job_snapshot=document.job_snapshot_id,
        opportunity_kind=document.opportunity_kind,
        opportunity_ref_id=document.opportunity_ref_id,
        opportunity_title=document.opportunity_title,
        metadata=metadata,
        parent_document_id=document.id,
        change_note=change_note or f"Duplicated from document #{document.id}",
    )
    return copy


def restore_version(
    document: ResumeDocument,
    version_number: int,
    *,
    user_id: Optional[int] = None,
) -> tuple:
    version = get_version(document, version_number)
    restored_content = version.to_dict(include_content=True)["content"]
    normalized = normalize_content(document.document_type, restored_content)
    document.content_json = json.dumps(normalized, ensure_ascii=False)
    document.plain_text = plain_text_for(document.document_type, normalized)
    new_version = save_version(
        document,
        user_id=user_id or document.user_id,
        change_source="RESTORE",
        change_note=f"Restored from version {version_number}",
        commit=False,
    )
    db.session.commit()
    return document, new_version


def soft_delete_document(document: ResumeDocument) -> ResumeDocument:
    if document.deleted_at:
        raise DocumentError("Document is already deleted.", code="ALREADY_DELETED", status=409)
    document.deleted_at = datetime.utcnow()
    document.status = "DELETED"
    db.session.commit()
    return document


def restore_document(document: ResumeDocument) -> ResumeDocument:
    if not document.deleted_at:
        raise DocumentError("Document is not deleted.", code="NOT_DELETED", status=409)
    document.deleted_at = None
    document.status = "ACTIVE"
    db.session.commit()
    return document


# ---------------------------------------------------------------------------
# Export + ATS check
# ---------------------------------------------------------------------------
def export_document(document: ResumeDocument, fmt: str):
    fmt_clean = str(fmt or "").strip().lower()
    if fmt_clean not in EXPORT_FORMATS:
        raise DocumentError("Supported export formats are PDF, DOCX and TXT.", code="INVALID_FORMAT", status=422)
    renderer = CareerDocumentRenderer()
    try:
        rendered = renderer.render(
            document_type=document.document_type,
            content=document.get_content(),
            settings=document_settings(document),
            title=document.title,
            format=fmt_clean,
        )
    except CareerDocumentRenderError as exc:
        raise DocumentError(str(exc), code="EXPORT_FAILED", status=500) from exc
    doc_kind = "Resume" if document.document_type == "RESUME" else "Cover-Letter"
    safe_title = clean_inline(document.title, max_length=80).replace(" ", "-") or doc_kind
    rendered.filename = f"{safe_title}.{fmt_clean}"
    return rendered


def ats_check_document(document: ResumeDocument) -> dict:
    content = document.get_content()
    text = document.plain_text or plain_text_for(document.document_type, content)
    if document.document_type == "COVER_LETTER":
        # Cover-letter content is plain prose; run the generic checks without
        # pretending it is a CV layout.
        result = analyze_ats(text, None, {"file_type": "txt", "multi_column": False, "tables": 0, "images": 0})
        result["document_type"] = "COVER_LETTER"
        return result
    diagnostics = {
        "file_type": "docx",
        "multi_column": False,
        "tables": 0,
        "images": 0,
        "text_boxes": False,
        "header_footer_contact": False,
    }
    result = analyze_ats(text, content, diagnostics)
    result["document_type"] = "RESUME"
    return result


# ---------------------------------------------------------------------------
# Uploaded resumes
# ---------------------------------------------------------------------------
def _file_store() -> PrivateCareerFileStore:
    return PrivateCareerFileStore()


def _resume_title(filename: str) -> str:
    stem = Path(filename or "Uploaded Resume").stem.replace("_", " ").replace("-", " ").strip()
    stem = " ".join(part for part in stem.split() if part)
    if not stem:
        return "Uploaded Resume"
    return clean_inline(stem, max_length=120)


def create_uploaded_resume(user: Any, *, filename: str, payload: bytes, claimed_mime: Optional[str] = None) -> dict:
    user_id = _user_id(user)
    parser = ResumeIntelligenceParser()
    try:
        parsed = parser.validate_and_extract(filename, payload)
    except ResumeParseError:
        raise
    store = _file_store()
    storage_key = store.save(user_id=user_id, filename=parsed["filename"], payload=payload)
    parse_meta = dict(parsed["metadata"])
    extracted_text = parse_meta.pop("extracted_text", parsed["raw_text"])
    try:
        template = resolve_template("traditional")
        document = create_document(
            user_id,
            document_type="RESUME",
            title=_resume_title(parsed["filename"]),
            content=parsed["content"],
            source_type="UPLOAD",
            template_key="traditional",
            accent_color=template["accent_color"],
            metadata={
                **parse_meta,
                "file_type": parse_meta.get("file_type"),
                "filename": parsed["filename"],
                "source_filename": parsed["filename"],
                "uploaded": True,
            },
            change_note=f"Uploaded {parsed['filename']}",
            commit=False,
        )
        upload = ResumeUpload(
            user_id=user_id,
            document_id=document.id,
            filename=parsed["filename"],
            content_type=parsed["content_type"],
            file_size=len(payload),
            content_hash=parsed["content_hash"],
            storage_key=storage_key,
            extraction_method=parsed["method"],
            extracted_text=extracted_text,
            parse_metadata_json=json.dumps(parse_meta, ensure_ascii=False),
        )
        db.session.add(upload)
        db.session.flush()
        meta = document.get_metadata()
        meta["upload_id"] = upload.id
        meta["content_hash"] = parsed["content_hash"]
        document.metadata_json = json.dumps(meta, ensure_ascii=False)
        db.session.commit()
    except Exception:
        db.session.rollback()
        try:
            store.delete(storage_key)
        except Exception:
            pass
        raise
    return {
        "document": document,
        "upload": upload,
        "parse": {
            "content": parsed["content"],
            "plain_text": parsed["plain_text"],
            "metadata": parse_meta,
            "content_hash": parsed["content_hash"],
            "method": parsed["method"],
            "filename": parsed["filename"],
            "requires_review": bool(parse_meta.get("requires_review")),
        },
    }


def get_owned_upload(user_id: int, upload_id: int) -> ResumeUpload:
    upload = ResumeUpload.query.filter_by(id=upload_id, user_id=user_id, deleted_at=None).first()
    if not upload:
        raise DocumentError("Upload not found.", code="UPLOAD_NOT_FOUND", status=404)
    return upload


def read_upload_bytes(upload: ResumeUpload) -> bytes:
    store = _file_store()
    target = (store.root / upload.storage_key).resolve()
    if store.root not in target.parents or not target.is_file():
        raise DocumentError("The original file is not available.", code="UPLOAD_FILE_MISSING", status=404)
    return target.read_bytes()


def update_parsed_document(user: Any, document_id: int, content: Any, *, mark_reviewed: bool = True) -> ResumeDocument:
    user_id = _user_id(user)
    document = get_owned_document(user_id, document_id)
    if document.document_type != "RESUME":
        raise DocumentError("Only resume documents can be corrected as parsed content.", code="INVALID_DOCUMENT_TYPE", status=422)
    normalized = normalize_content("RESUME", content)
    document.content_json = json.dumps(normalized, ensure_ascii=False)
    document.plain_text = plain_text_for("RESUME", normalized)
    meta = document.get_metadata()
    meta["reviewed"] = bool(mark_reviewed)
    meta["reviewed_at"] = datetime.utcnow().isoformat() + "Z"
    meta["requires_review"] = False
    document.metadata_json = json.dumps(meta, ensure_ascii=False)
    save_version(
        document,
        user_id=user_id,
        change_source="PARSED_REVIEW",
        change_note="User reviewed and corrected parsed content",
        commit=False,
    )
    upload_id = meta.get("upload_id")
    if upload_id:
        upload = ResumeUpload.query.filter_by(id=upload_id, user_id=user_id).first()
        if upload:
            upload_meta = upload.get_parse_metadata()
            upload_meta["reviewed"] = True
            upload_meta["reviewed_at"] = meta["reviewed_at"]
            upload_meta["requires_review"] = False
            upload.parse_metadata_json = json.dumps(upload_meta, ensure_ascii=False)
    db.session.commit()
    return document


def section_type_options() -> List[dict]:
    return [
        {"type": sec_type, "default_title": RI_SECTION_DEFAULT_TITLES.get(sec_type, sec_type.title())}
        for sec_type in RI_SECTION_TYPES
    ]
