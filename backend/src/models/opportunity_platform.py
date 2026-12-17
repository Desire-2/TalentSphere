"""
Opportunity intelligence, career workspace and AI agent models.

These tables extend the existing Job/Scholarship domain rather than duplicating
it. Jobs remain the canonical record for every opportunity type; scholarship
records keep their own funding-specific structure. `opportunity_kind` plus
`opportunity_ref_id` provide a stable, kind-aware reference across matches,
documents, saved records and application history.
"""

import json
from datetime import datetime

from src.models.user import db


OPPORTUNITY_TYPES = (
    'full_time_job',
    'part_time_job',
    'remote_job',
    'internship',
    'graduate_program',
    'scholarship',
    'fellowship',
    'grant',
    'competition',
    'hackathon',
    'volunteering',
    'apprenticeship',
    'freelance',
    'training',
    'entrepreneurship',
    'research',
)

OPPORTUNITY_KINDS = ('job', 'scholarship')

APPLICATION_STATUSES = (
    'draft',
    'preparing',
    'ready_for_review',
    'approved',
    'submitted',
    'under_review',
    'shortlisted',
    'interview',
    'assessment',
    'offer',
    'accepted',
    'rejected',
    'withdrawn',
    'archived',
)

DOCUMENT_TYPES = ('cv', 'cover_letter', 'personal_statement', 'supporting_note')


def _json_load(value, default):
    if value in (None, ''):
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _json_dump(value):
    return json.dumps(value if value is not None else {}, ensure_ascii=False)


class OpportunityMatch(db.Model):
    """Versioned, explainable candidate-to-opportunity match evaluation."""

    __tablename__ = 'opportunity_matches'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    opportunity_kind = db.Column(db.String(20), nullable=False)  # job | scholarship
    opportunity_ref_id = db.Column(db.Integer, nullable=False, index=True)

    score = db.Column(db.Integer, nullable=False, default=0)
    relevance_score = db.Column(db.Integer, nullable=False, default=0)
    eligibility_status = db.Column(db.String(20), nullable=False, default='unknown')  # eligible | partial | ineligible | unknown
    response_likelihood = db.Column(db.String(20), default='unknown')  # low | medium | high | unknown

    eligibility_reasons = db.Column(db.Text)  # JSON list
    breakdown = db.Column(db.Text)  # JSON object of weighted criteria
    missing_requirements = db.Column(db.Text)  # JSON list
    strengths = db.Column(db.Text)  # JSON list
    explanation = db.Column(db.Text)
    improvement_actions = db.Column(db.Text)  # JSON list

    scoring_version = db.Column(db.String(20), nullable=False, default='v1')
    evaluated_at = db.Column(db.DateTime, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint(
            'user_id', 'opportunity_kind', 'opportunity_ref_id',
            name='unique_user_opportunity_match',
        ),
        db.Index('ix_opportunity_match_user_score', 'user_id', 'score'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'opportunity_kind': self.opportunity_kind,
            'opportunity_ref_id': self.opportunity_ref_id,
            'score': self.score,
            'relevance_score': self.relevance_score,
            'eligibility_status': self.eligibility_status,
            'response_likelihood': self.response_likelihood,
            'eligibility_reasons': _json_load(self.eligibility_reasons, []),
            'breakdown': _json_load(self.breakdown, {}),
            'missing_requirements': _json_load(self.missing_requirements, []),
            'strengths': _json_load(self.strengths, []),
            'explanation': self.explanation,
            'improvement_actions': _json_load(self.improvement_actions, []),
            'scoring_version': self.scoring_version,
            'evaluated_at': self.evaluated_at.isoformat() if self.evaluated_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class CandidateCareerPreference(db.Model):
    """Structured career preferences used by discovery, matching and the agent."""

    __tablename__ = 'candidate_career_preferences'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True, index=True)

    target_roles = db.Column(db.Text)  # JSON list
    opportunity_types = db.Column(db.Text)  # JSON list of OPPORTUNITY_TYPES
    preferred_locations = db.Column(db.Text)  # JSON list
    preferred_countries = db.Column(db.Text)  # JSON list
    work_modes = db.Column(db.Text)  # JSON list: remote, hybrid, onsite
    industries = db.Column(db.Text)  # JSON list
    languages = db.Column(db.Text)  # JSON list
    min_compensation = db.Column(db.Integer)
    currency = db.Column(db.String(10), default='RWF')
    availability = db.Column(db.String(50))
    deal_breakers = db.Column(db.Text)  # JSON list
    career_goal = db.Column(db.Text)
    biggest_challenge = db.Column(db.Text)

    onboarding_completed = db.Column(db.Boolean, default=False)
    last_reviewed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'target_roles': _json_load(self.target_roles, []),
            'opportunity_types': _json_load(self.opportunity_types, []),
            'preferred_locations': _json_load(self.preferred_locations, []),
            'preferred_countries': _json_load(self.preferred_countries, []),
            'work_modes': _json_load(self.work_modes, []),
            'industries': _json_load(self.industries, []),
            'languages': _json_load(self.languages, []),
            'min_compensation': self.min_compensation,
            'currency': self.currency,
            'availability': self.availability,
            'deal_breakers': _json_load(self.deal_breakers, []),
            'career_goal': self.career_goal,
            'biggest_challenge': self.biggest_challenge,
            'onboarding_completed': self.onboarding_completed,
            'last_reviewed_at': self.last_reviewed_at.isoformat() if self.last_reviewed_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class CandidateDocument(db.Model):
    """Versioned CV, cover letter or statement generated for a real opportunity."""

    __tablename__ = 'candidate_documents'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    document_type = db.Column(db.String(30), nullable=False)
    opportunity_kind = db.Column(db.String(20))  # job | scholarship | None for master CV
    opportunity_ref_id = db.Column(db.Integer)
    opportunity_title = db.Column(db.String(500))

    title = db.Column(db.String(300), nullable=False)
    version = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(30), nullable=False, default='draft')  # draft | approved | archived
    is_primary = db.Column(db.Boolean, default=False)

    content_json = db.Column(db.Text)  # structured sections
    content_html = db.Column(db.Text)
    plain_text = db.Column(db.Text)
    file_url = db.Column(db.String(500))
    template = db.Column(db.String(50), default='afritech-clean')

    ai_provider = db.Column(db.String(50))
    ai_model = db.Column(db.String(100))
    generation_notes = db.Column(db.Text)
    source_facts = db.Column(db.Text)  # JSON list of profile facts used

    approved_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.Index('ix_candidate_document_user_type', 'user_id', 'document_type'),
        db.Index('ix_candidate_document_opportunity', 'user_id', 'opportunity_kind', 'opportunity_ref_id'),
    )

    def to_dict(self, include_content=True):
        data = {
            'id': self.id,
            'user_id': self.user_id,
            'document_type': self.document_type,
            'opportunity_kind': self.opportunity_kind,
            'opportunity_ref_id': self.opportunity_ref_id,
            'opportunity_title': self.opportunity_title,
            'title': self.title,
            'version': self.version,
            'status': self.status,
            'is_primary': self.is_primary,
            'file_url': self.file_url,
            'template': self.template,
            'ai_provider': self.ai_provider,
            'ai_model': self.ai_model,
            'generation_notes': self.generation_notes,
            'source_facts': _json_load(self.source_facts, []),
            'approved_at': self.approved_at.isoformat() if self.approved_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_content:
            data['content'] = _json_load(self.content_json, {})
            data['content_html'] = self.content_html
            data['plain_text'] = self.plain_text
        return data


class ApplicationStatusEvent(db.Model):
    """Auditable status timeline shared by job and scholarship applications."""

    __tablename__ = 'application_status_events'

    id = db.Column(db.Integer, primary_key=True)
    application_kind = db.Column(db.String(20), nullable=False)  # job | scholarship
    application_id = db.Column(db.Integer, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    actor_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    from_status = db.Column(db.String(50))
    to_status = db.Column(db.String(50), nullable=False)
    note = db.Column(db.Text)
    metadata_json = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'application_kind': self.application_kind,
            'application_id': self.application_id,
            'user_id': self.user_id,
            'actor_id': self.actor_id,
            'from_status': self.from_status,
            'to_status': self.to_status,
            'note': self.note,
            'metadata': _json_load(self.metadata_json, {}),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Conversation(db.Model):
    __tablename__ = 'conversations'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    title = db.Column(db.String(300), default='New conversation')
    context = db.Column(db.Text)  # JSON context snapshot
    is_archived = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_message_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    messages = db.relationship(
        'ConversationMessage', backref='conversation', lazy='dynamic',
        cascade='all, delete-orphan',
    )

    def to_dict(self, include_messages=False):
        data = {
            'id': self.id,
            'user_id': self.user_id,
            'title': self.title,
            'context': _json_load(self.context, {}),
            'is_archived': self.is_archived,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'last_message_at': self.last_message_at.isoformat() if self.last_message_at else None,
            'message_count': self.messages.count(),
        }
        if include_messages:
            data['messages'] = [
                m.to_dict() for m in self.messages.order_by(ConversationMessage.created_at.asc()).all()
            ]
        return data


class ConversationMessage(db.Model):
    __tablename__ = 'conversation_messages'

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversations.id'), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False)  # user | assistant | system | tool
    content = db.Column(db.Text, nullable=False)
    payload = db.Column(db.Text)  # JSON cards, citations, suggested actions
    model = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'conversation_id': self.conversation_id,
            'role': self.role,
            'content': self.content,
            'payload': _json_load(self.payload, {}),
            'model': self.model,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class AgentRun(db.Model):
    __tablename__ = 'agent_runs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversations.id'), index=True)
    task_type = db.Column(db.String(50), nullable=False)
    provider = db.Column(db.String(50))
    model = db.Column(db.String(100))
    status = db.Column(db.String(30), nullable=False, default='running')  # running | success | failed | fallback
    latency_ms = db.Column(db.Integer)
    prompt_tokens = db.Column(db.Integer)
    completion_tokens = db.Column(db.Integer)
    error = db.Column(db.Text)
    metadata_json = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'conversation_id': self.conversation_id,
            'task_type': self.task_type,
            'provider': self.provider,
            'model': self.model,
            'status': self.status,
            'latency_ms': self.latency_ms,
            'error': self.error,
            'metadata': _json_load(self.metadata_json, {}),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class AgentAction(db.Model):
    """Proposed state change that requires explicit candidate confirmation."""

    __tablename__ = 'agent_actions'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversations.id'), index=True)
    message_id = db.Column(db.Integer, db.ForeignKey('conversation_messages.id'), index=True)
    action_type = db.Column(db.String(50), nullable=False)
    payload = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False, default='proposed')  # proposed | confirmed | dismissed | failed
    result = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'conversation_id': self.conversation_id,
            'message_id': self.message_id,
            'action_type': self.action_type,
            'payload': _json_load(self.payload, {}),
            'status': self.status,
            'result': _json_load(self.result, {}),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'resolved_at': self.resolved_at.isoformat() if self.resolved_at else None,
        }


class CandidateEvidence(db.Model):
    """Candidate-owned proof of skills: courses, certificates, projects, assessments.

    Records created in-product are `internal`. External providers are only written
    by a real, configured sync — never fabricated.
    """

    __tablename__ = 'candidate_evidence'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    provider = db.Column(db.String(50), nullable=False, default='internal')  # internal | lms | talent_passport
    external_id = db.Column(db.String(200), nullable=False)
    evidence_type = db.Column(db.String(50), nullable=False)  # course | certificate | project | skill | assessment | achievement
    title = db.Column(db.String(300), nullable=False)
    description = db.Column(db.Text)
    skills = db.Column(db.Text)
    url = db.Column(db.String(500))
    verified = db.Column(db.Boolean, default=False)
    issued_at = db.Column(db.DateTime)
    payload = db.Column(db.Text)
    synced_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('user_id', 'provider', 'external_id', name='unique_user_candidate_evidence'),
    )

    def to_dict(self):
        return {
            'id': self.id,
            'provider': self.provider,
            'external_id': self.external_id,
            'evidence_type': self.evidence_type,
            'title': self.title,
            'description': self.description,
            'skills': _json_load(self.skills, []),
            'url': self.url,
            'verified': self.verified,
            'issued_at': self.issued_at.isoformat() if self.issued_at else None,
            'synced_at': self.synced_at.isoformat() if self.synced_at else None,
        }


class CvImport(db.Model):
    """A CV upload held for explicit review before anything touches the profile.

    Extraction and parsing only create this record. Profile data is written by
    the review/apply endpoint after the candidate selects individual items, so
    an uploaded document can never silently overwrite an existing profile.
    """

    __tablename__ = 'cv_imports'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False, default='pending_review')
    # pending_review | applied | partially_applied | rejected

    original_filename = db.Column(db.String(300))
    stored_path = db.Column(db.String(500))  # private, server-side; never a public URL
    mime_type = db.Column(db.String(100))
    file_size = db.Column(db.Integer)
    file_checksum = db.Column(db.String(64))

    extracted_text = db.Column(db.Text)
    parsed_profile = db.Column(db.Text)  # JSON produced by the extractor
    review_items = db.Column(db.Text)  # JSON list of reviewable proposals + decisions
    provenance = db.Column(db.Text)  # JSON: parser, model, confidence, timestamps
    error = db.Column(db.Text)
    applied_summary = db.Column(db.Text)  # JSON summary of the last apply operation

    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    reviewed_at = db.Column(db.DateTime)
    applied_at = db.Column(db.DateTime)

    def to_dict(self, include_text=False):
        data = {
            'id': self.id,
            'user_id': self.user_id,
            'status': self.status,
            'original_filename': self.original_filename,
            'mime_type': self.mime_type,
            'file_size': self.file_size,
            'items': _json_load(self.review_items, []),
            'provenance': _json_load(self.provenance, {}),
            'error': self.error,
            'applied_summary': _json_load(self.applied_summary, {}),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'reviewed_at': self.reviewed_at.isoformat() if self.reviewed_at else None,
            'applied_at': self.applied_at.isoformat() if self.applied_at else None,
        }
        if include_text:
            data['extracted_text'] = self.extracted_text
            data['parsed_profile'] = _json_load(self.parsed_profile, {})
        return data


class ProfileFieldProvenance(db.Model):
    """Source tracking for profile values that came from an imported CV.

    `verified` stays False for CV imports: extracted data is self-reported,
    not proof of a qualification. Verified evidence lives in CandidateEvidence.
    """

    __tablename__ = 'profile_field_provenance'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    cv_import_id = db.Column(db.Integer, db.ForeignKey('cv_imports.id'), index=True)
    entity_type = db.Column(db.String(60), nullable=False)  # scalar | work_experience | education ...
    entity_id = db.Column(db.Integer)
    field_path = db.Column(db.String(200))
    confidence = db.Column(db.String(20))
    source = db.Column(db.String(50), nullable=False, default='cv_import')
    verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'entity_type': self.entity_type,
            'entity_id': self.entity_id,
            'field_path': self.field_path,
            'confidence': self.confidence,
            'source': self.source,
            'verified': bool(self.verified),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    action = db.Column(db.String(100), nullable=False, index=True)
    entity_type = db.Column(db.String(50))
    entity_id = db.Column(db.Integer)
    metadata_json = db.Column(db.Text)
    ip_address = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'actor_id': self.actor_id,
            'action': self.action,
            'entity_type': self.entity_type,
            'entity_id': self.entity_id,
            'metadata': _json_load(self.metadata_json, {}),
            'ip_address': self.ip_address,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class OpportunityReport(db.Model):
    __tablename__ = 'opportunity_reports'

    id = db.Column(db.Integer, primary_key=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    opportunity_kind = db.Column(db.String(20), nullable=False)
    opportunity_ref_id = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(100), nullable=False)
    details = db.Column(db.Text)
    status = db.Column(db.String(20), default='open')  # open | reviewed | dismissed
    reviewed_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    reviewed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'reporter_id': self.reporter_id,
            'opportunity_kind': self.opportunity_kind,
            'opportunity_ref_id': self.opportunity_ref_id,
            'reason': self.reason,
            'details': self.details,
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
