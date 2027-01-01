"""Persistent models for the TalentSphere Resume Intelligence Engine.

All tables are additive (``ri_`` prefix) and coexist with Career Studio
(``career_*``) and the opportunity platform (``candidate_*``) tables. Existing
rows are never altered by the Resume Intelligence Engine.
"""

from __future__ import annotations

from datetime import datetime
import json

from src.models.user import db


def _loads(value, default):
    if value in (None, ""):
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return default
    return parsed if isinstance(parsed, type(default)) else default


def _iso(value):
    if not value:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


class ResumeUpload(db.Model):
    """Immutable uploaded original resume or JD file stored privately."""

    __tablename__ = "ri_uploads"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    document_id = db.Column(db.Integer, db.ForeignKey("ri_documents.id"), nullable=True, index=True)
    filename = db.Column(db.String(255), nullable=False)
    content_type = db.Column(db.String(120), nullable=False)
    file_size = db.Column(db.Integer, nullable=False)
    content_hash = db.Column(db.String(128), nullable=False, index=True)
    storage_key = db.Column(db.String(600), nullable=False, unique=True)
    extraction_method = db.Column(db.String(80))
    extracted_text = db.Column(db.Text)
    parse_metadata_json = db.Column(db.Text, default="{}", nullable=False)
    deleted_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.Index("ix_ri_uploads_user_hash", "user_id", "content_hash"),
    )

    document = db.relationship("ResumeDocument", foreign_keys=[document_id])

    def get_parse_metadata(self):
        return _loads(self.parse_metadata_json, {})

    def to_dict(self, include_text: bool = False):
        data = {
            "id": self.id,
            "document_id": self.document_id,
            "filename": self.filename,
            "content_type": self.content_type,
            "file_size": self.file_size,
            "content_hash": self.content_hash,
            "extraction_method": self.extraction_method,
            "parse_metadata": self.get_parse_metadata(),
            "created_at": _iso(self.created_at),
        }
        if include_text:
            data["extracted_text"] = self.extracted_text or ""
        return data


class ResumeJobSnapshot(db.Model):
    """Normalized job target from an opportunity, pasted text, upload or URL."""

    __tablename__ = "ri_job_snapshots"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    source_type = db.Column(db.String(20), nullable=False)  # OPPORTUNITY, PASTED, UPLOAD, URL
    opportunity_kind = db.Column(db.String(20))
    opportunity_ref_id = db.Column(db.Integer)
    title = db.Column(db.String(400))
    company = db.Column(db.String(300))
    location = db.Column(db.String(255))
    source_url = db.Column(db.String(1200))
    raw_text = db.Column(db.Text, nullable=False, default="")
    cleaned_text = db.Column(db.Text, nullable=False, default="")
    parsed_json = db.Column(db.Text, nullable=False, default="{}")
    source_hash = db.Column(db.String(128), nullable=False, index=True)
    requires_review = db.Column(db.Boolean, default=False, nullable=False)
    metadata_json = db.Column(db.Text, default="{}", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("user_id", "source_hash", name="uq_ri_job_snapshot_user_hash"),
        db.Index("ix_ri_job_snapshot_user_created", "user_id", "created_at"),
    )

    def get_parsed(self):
        return _loads(self.parsed_json, {})

    def get_metadata(self):
        return _loads(self.metadata_json, {})

    def to_dict(self, include_text: bool = False):
        data = {
            "id": self.id,
            "source_type": self.source_type,
            "opportunity_kind": self.opportunity_kind,
            "opportunity_ref_id": self.opportunity_ref_id,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "source_url": self.source_url,
            "parsed": self.get_parsed(),
            "source_hash": self.source_hash,
            "requires_review": self.requires_review,
            "metadata": self.get_metadata(),
            "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at),
        }
        if include_text:
            data["raw_text"] = self.raw_text or ""
            data["cleaned_text"] = self.cleaned_text or ""
        return data


class ResumeDocument(db.Model):
    """Workspace document: original, optimized, tailored CV, or cover letter."""

    __tablename__ = "ri_documents"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    document_type = db.Column(db.String(20), nullable=False, index=True)  # RESUME, COVER_LETTER
    title = db.Column(db.String(255), nullable=False, default="Untitled document")
    source_type = db.Column(db.String(30), nullable=False, default="BUILDER")
    status = db.Column(db.String(20), nullable=False, default="ACTIVE", index=True)
    parent_document_id = db.Column(db.Integer, db.ForeignKey("ri_documents.id"), nullable=True, index=True)
    job_snapshot_id = db.Column(db.Integer, db.ForeignKey("ri_job_snapshots.id"), nullable=True, index=True)
    opportunity_kind = db.Column(db.String(20))
    opportunity_ref_id = db.Column(db.Integer)
    opportunity_title = db.Column(db.String(400))
    template_key = db.Column(db.String(80), nullable=False, default="modern_professional")
    accent_color = db.Column(db.String(20), default="#0F766E")
    content_json = db.Column(db.Text, nullable=False, default="{}")
    plain_text = db.Column(db.Text, nullable=False, default="")
    current_version_number = db.Column(db.Integer, nullable=False, default=0)
    metadata_json = db.Column(db.Text, nullable=False, default="{}")
    deleted_at = db.Column(db.DateTime, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.Index("ix_ri_documents_user_type_deleted", "user_id", "document_type", "deleted_at"),
        db.Index("ix_ri_documents_user_updated", "user_id", "updated_at"),
    )

    parent = db.relationship("ResumeDocument", remote_side=[id], foreign_keys=[parent_document_id])
    job_snapshot = db.relationship("ResumeJobSnapshot", foreign_keys=[job_snapshot_id])

    def get_content(self):
        return _loads(self.content_json, {})

    def get_metadata(self):
        return _loads(self.metadata_json, {})

    def to_summary(self):
        """Metadata-only payload used by the workspace library."""
        metadata = self.get_metadata()
        sources = metadata.get("sources") if isinstance(metadata.get("sources"), dict) else {}
        company = sources.get("company") or metadata.get("company") or ""
        role = sources.get("job_title") or metadata.get("role") or ""
        return {
            "id": self.id,
            "document_type": self.document_type,
            "title": self.title,
            "source_type": self.source_type,
            "status": self.status,
            "parent_document_id": self.parent_document_id,
            "job_snapshot_id": self.job_snapshot_id,
            "opportunity_kind": self.opportunity_kind,
            "opportunity_ref_id": self.opportunity_ref_id,
            "opportunity_title": self.opportunity_title,
            "template_key": self.template_key,
            "accent_color": self.accent_color,
            "current_version_number": self.current_version_number,
            "company_name": company or None,
            "role_title": role or None,
            "hiring_manager": metadata.get("hiring_manager") or None,
            "metadata": metadata,
            "deleted_at": _iso(self.deleted_at),
            "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at),
        }

    def to_dict(self, include_content: bool = True):
        data = self.to_summary()
        if include_content:
            data["content"] = self.get_content()
            data["plain_text"] = self.plain_text or ""
        return data


class ResumeDocumentVersion(db.Model):
    """Immutable version snapshot of a Resume Intelligence document."""

    __tablename__ = "ri_document_versions"

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey("ri_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number = db.Column(db.Integer, nullable=False)
    content_json = db.Column(db.Text, nullable=False, default="{}")
    plain_text = db.Column(db.Text, nullable=False, default="")
    change_source = db.Column(db.String(40), nullable=False, default="EDIT")
    change_note = db.Column(db.String(500))
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("document_id", "version_number", name="uq_ri_document_version"),
    )

    document = db.relationship("ResumeDocument", backref=db.backref("versions", lazy="dynamic", cascade="all, delete-orphan"))

    def to_dict(self, include_content: bool = False):
        data = {
            "id": self.id,
            "document_id": self.document_id,
            "version_number": self.version_number,
            "change_source": self.change_source,
            "change_note": self.change_note,
            "created_at": _iso(self.created_at),
        }
        if include_content:
            data["content"] = _loads(self.content_json, {})
            data["plain_text"] = self.plain_text or ""
        return data


class ResumeMatchReport(db.Model):
    """Persisted deterministic resume-to-job match report."""

    __tablename__ = "ri_match_reports"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    document_id = db.Column(db.Integer, db.ForeignKey("ri_documents.id"), nullable=False, index=True)
    document_version_number = db.Column(db.Integer, default=0, nullable=False)
    job_snapshot_id = db.Column(db.Integer, db.ForeignKey("ri_job_snapshots.id"), nullable=False, index=True)
    overall_score = db.Column(db.Float, nullable=False, default=0.0)
    band = db.Column(db.String(30), nullable=False, default="needs_work")
    weights_json = db.Column(db.Text, nullable=False, default="{}")
    category_scores_json = db.Column(db.Text, nullable=False, default="{}")
    report_json = db.Column(db.Text, nullable=False, default="{}")
    engine_version = db.Column(db.String(30), nullable=False, default="ts-rie-1.0")
    duration_ms = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.Index("ix_ri_reports_user_created", "user_id", "created_at"),
        db.Index("ix_ri_reports_doc_job", "document_id", "job_snapshot_id", "created_at"),
    )

    document = db.relationship("ResumeDocument", foreign_keys=[document_id])
    job_snapshot = db.relationship("ResumeJobSnapshot", foreign_keys=[job_snapshot_id])

    def get_report(self):
        return _loads(self.report_json, {})

    def to_dict(self, include_report: bool = True, include_text: bool = True):
        data = {
            "id": self.id,
            "document_id": self.document_id,
            "document_title": self.document.title if self.document else None,
            "document_version_number": self.document_version_number,
            "job_snapshot_id": self.job_snapshot_id,
            "job_title": self.job_snapshot.title if self.job_snapshot else None,
            "job_company": self.job_snapshot.company if self.job_snapshot else None,
            "overall_score": round(self.overall_score or 0.0, 1),
            "band": self.band,
            "weights": _loads(self.weights_json, {}),
            "category_scores": _loads(self.category_scores_json, {}),
            "engine_version": self.engine_version,
            "duration_ms": self.duration_ms,
            "created_at": _iso(self.created_at),
        }
        if include_report:
            report = self.get_report()
            data["report"] = report
            if not include_text:
                report = dict(report)
                report.pop("resume_text", None)
                report.pop("job_text", None)
                data["report"] = report
        return data


class ResumeOptimizationSession(db.Model):
    """A reviewable optimization workspace; never mutates the source document."""

    __tablename__ = "ri_optimization_sessions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    document_id = db.Column(db.Integer, db.ForeignKey("ri_documents.id"), nullable=False, index=True)
    job_snapshot_id = db.Column(db.Integer, db.ForeignKey("ri_job_snapshots.id"), nullable=False, index=True)
    match_report_id = db.Column(db.Integer, db.ForeignKey("ri_match_reports.id"), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="ACTIVE", index=True)
    weights_json = db.Column(db.Text, nullable=False, default="{}")
    exclude_keywords_json = db.Column(db.Text, nullable=False, default="[]")
    original_content_json = db.Column(db.Text, nullable=False, default="{}")
    original_plain_text = db.Column(db.Text, nullable=False, default="")
    working_content_json = db.Column(db.Text, nullable=False, default="{}")
    working_plain_text = db.Column(db.Text, nullable=False, default="")
    before_score = db.Column(db.Float, nullable=False, default=0.0)
    after_score = db.Column(db.Float, nullable=False, default=0.0)
    before_report_json = db.Column(db.Text, nullable=False, default="{}")
    after_report_json = db.Column(db.Text, nullable=False, default="{}")
    working_revision = db.Column(db.Integer, nullable=False, default=0)
    manual_edit_count = db.Column(db.Integer, nullable=False, default=0)
    committed_document_id = db.Column(db.Integer, db.ForeignKey("ri_documents.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    document = db.relationship("ResumeDocument", foreign_keys=[document_id])
    job_snapshot = db.relationship("ResumeJobSnapshot", foreign_keys=[job_snapshot_id])
    committed_document = db.relationship("ResumeDocument", foreign_keys=[committed_document_id])
    proposals = db.relationship(
        "ResumeOptimizationProposal",
        backref="session",
        lazy="dynamic",
        order_by="ResumeOptimizationProposal.id",
        cascade="all, delete-orphan",
    )

    def get_working_content(self):
        return _loads(self.working_content_json, {})

    def get_original_content(self):
        return _loads(self.original_content_json, {})

    def get_weights(self):
        return _loads(self.weights_json, {})

    def get_excluded(self):
        return _loads(self.exclude_keywords_json, [])

    def to_summary(self):
        return {
            "id": self.id,
            "document_id": self.document_id,
            "document_title": self.document.title if self.document else None,
            "job_snapshot_id": self.job_snapshot_id,
            "job_title": self.job_snapshot.title if self.job_snapshot else None,
            "job_company": self.job_snapshot.company if self.job_snapshot else None,
            "match_report_id": self.match_report_id,
            "status": self.status,
            "before_score": round(self.before_score or 0.0, 1),
            "after_score": round(self.after_score or 0.0, 1),
            "working_revision": self.working_revision,
            "manual_edit_count": self.manual_edit_count,
            "committed_document_id": self.committed_document_id,
            "weights": self.get_weights(),
            "exclude_keywords": self.get_excluded(),
            "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at),
        }

    def to_dict(self, include_content: bool = True):
        data = self.to_summary()
        if include_content:
            data["original_content"] = self.get_original_content()
            data["working_content"] = self.get_working_content()
            data["original_plain_text"] = self.original_plain_text or ""
            data["working_plain_text"] = self.working_plain_text or ""
            data["before_report"] = _loads(self.before_report_json, {})
            data["after_report"] = _loads(self.after_report_json, {})
        return data


class ResumeOptimizationProposal(db.Model):
    """One reviewable suggestion with a five-part explanation."""

    __tablename__ = "ri_optimization_proposals"

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("ri_optimization_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    section_id = db.Column(db.String(160))
    section_title = db.Column(db.String(160))
    entry_id = db.Column(db.String(160))
    target_path_json = db.Column(db.Text, nullable=False, default="{}")
    proposal_type = db.Column(db.String(40), nullable=False, default="improve")
    title = db.Column(db.String(255), nullable=False, default="")
    what = db.Column(db.Text, nullable=False, default="")
    why = db.Column(db.Text, nullable=False, default="")
    where = db.Column(db.Text, nullable=False, default="")
    improve = db.Column(db.Text, nullable=False, default="")
    correction = db.Column(db.Text, nullable=False, default="")
    original_text = db.Column(db.Text, nullable=False, default="")
    proposed_text = db.Column(db.Text, nullable=False, default="")
    placeholders_json = db.Column(db.Text, nullable=False, default="[]")
    keywords_json = db.Column(db.Text, nullable=False, default="[]")
    status = db.Column(db.String(20), nullable=False, default="PROPOSED", index=True)
    risk_level = db.Column(db.String(20), nullable=False, default="low")
    source = db.Column(db.String(20), nullable=False, default="DETERMINISTIC")
    stale = db.Column(db.Boolean, nullable=False, default=False)
    applied_patch_json = db.Column(db.Text, nullable=False, default="{}")
    decided_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.Index("ix_ri_proposals_session_status", "session_id", "status"),
    )

    def get_target(self):
        return _loads(self.target_path_json, {})

    def to_dict(self):
        return {
            "id": self.id,
            "session_id": self.session_id,
            "section_id": self.section_id,
            "section_title": self.section_title,
            "entry_id": self.entry_id,
            "target": self.get_target(),
            "proposal_type": self.proposal_type,
            "title": self.title,
            "what": self.what,
            "why": self.why,
            "where": self.where,
            "improve": self.improve,
            "correction": self.correction,
            "original_text": self.original_text,
            "proposed_text": self.proposed_text,
            "placeholders": _loads(self.placeholders_json, []),
            "keywords": _loads(self.keywords_json, []),
            "status": self.status,
            "risk_level": self.risk_level,
            "source": self.source,
            "stale": bool(self.stale),
            "decided_at": _iso(self.decided_at),
            "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at),
        }


class ResumeAgentContext(db.Model):
    """Persistent Career Agent working context for resume workflows."""

    __tablename__ = "ri_agent_contexts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # 0 represents the user's default context outside a conversation.
    conversation_id = db.Column(db.Integer, nullable=False, default=0)
    opportunity_kind = db.Column(db.String(20))
    opportunity_ref_id = db.Column(db.Integer)
    job_snapshot_id = db.Column(db.Integer, db.ForeignKey("ri_job_snapshots.id"), nullable=True)
    resume_document_id = db.Column(db.Integer, db.ForeignKey("ri_documents.id"), nullable=True)
    resume_version_number = db.Column(db.Integer)
    match_report_id = db.Column(db.Integer, db.ForeignKey("ri_match_reports.id"), nullable=True)
    optimization_session_id = db.Column(db.Integer, db.ForeignKey("ri_optimization_sessions.id"), nullable=True)
    cover_letter_document_id = db.Column(db.Integer, db.ForeignKey("ri_documents.id"), nullable=True)
    accepted_recommendations_json = db.Column(db.Text, nullable=False, default="[]")
    last_intent = db.Column(db.String(60))
    working_payload_json = db.Column(db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("user_id", "conversation_id", name="uq_ri_agent_context"),
    )

    def get_working_payload(self):
        return _loads(self.working_payload_json, {})

    def get_accepted_recommendations(self):
        return _loads(self.accepted_recommendations_json, [])

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "conversation_id": self.conversation_id,
            "opportunity_kind": self.opportunity_kind,
            "opportunity_ref_id": self.opportunity_ref_id,
            "job_snapshot_id": self.job_snapshot_id,
            "resume_document_id": self.resume_document_id,
            "resume_version_number": self.resume_version_number,
            "match_report_id": self.match_report_id,
            "optimization_session_id": self.optimization_session_id,
            "cover_letter_document_id": self.cover_letter_document_id,
            "accepted_recommendations": self.get_accepted_recommendations(),
            "last_intent": self.last_intent,
            "working_payload": self.get_working_payload(),
            "updated_at": _iso(self.updated_at),
        }


class ResumeUsage(db.Model):
    """Monthly free-tier usage counter for Resume Intelligence features."""

    __tablename__ = "ri_usage"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    feature = db.Column(db.String(40), nullable=False)
    period_key = db.Column(db.String(10), nullable=False)  # YYYY-MM
    used = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        db.UniqueConstraint("user_id", "feature", "period_key", name="uq_ri_usage_period"),
    )


RESUME_INTELLIGENCE_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS ix_ri_uploads_user_hash ON ri_uploads (user_id, content_hash)",
    "CREATE INDEX IF NOT EXISTS ix_ri_job_snapshot_user_created ON ri_job_snapshots (user_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_ri_documents_user_type_deleted ON ri_documents (user_id, document_type, deleted_at)",
    "CREATE INDEX IF NOT EXISTS ix_ri_documents_user_updated ON ri_documents (user_id, updated_at)",
    "CREATE INDEX IF NOT EXISTS ix_ri_reports_user_created ON ri_match_reports (user_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_ri_reports_doc_job ON ri_match_reports (document_id, job_snapshot_id, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_ri_proposals_session_status ON ri_optimization_proposals (session_id, status)",
)


def ensure_resume_intelligence_indexes() -> None:
    """Best-effort additive index creation for pre-existing databases."""
    for statement in RESUME_INTELLIGENCE_INDEX_SQL:
        try:
            db.session.execute(db.text(statement))
        except Exception:
            # Some databases create indexes implicitly with the table; the
            # helper is only an optimization and must never block boot.
            db.session.rollback()
    db.session.commit()


def ensure_resume_intelligence_tables() -> None:
    """Create the additive ``ri_*`` tables/indexes on pre-existing databases.

    Called alongside ``ensure_career_agent_indexes()`` during application boot
    paths so deployments that already have a schema pick up the new tables
    without a manual migration. Safe to call repeatedly and never raises.
    """
    try:
        db.create_all()
    except Exception:
        try:
            db.session.rollback()
        except Exception:
            pass
    ensure_resume_intelligence_indexes()
