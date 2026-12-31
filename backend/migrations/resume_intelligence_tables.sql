-- TalentSphere Resume Intelligence Engine: additive schema (ts-rie-1.0).
-- The application normally creates these tables via db.create_all() and
-- ensure_resume_intelligence_tables(); this script is the equivalent additive
-- migration for managed PostgreSQL environments.
--
-- It only creates new ri_* tables/indexes and never alters or drops existing
-- Career Studio (career_*), opportunity platform (candidate_*, conversations,
-- agent_*) or profile tables.

CREATE TABLE IF NOT EXISTS ri_job_snapshots (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    source_type VARCHAR(20) NOT NULL,              -- OPPORTUNITY | PASTED | UPLOAD | URL
    opportunity_kind VARCHAR(20),
    opportunity_ref_id INTEGER,
    title VARCHAR(400),
    company VARCHAR(300),
    location VARCHAR(255),
    source_url VARCHAR(1200),
    raw_text TEXT NOT NULL DEFAULT '',
    cleaned_text TEXT NOT NULL DEFAULT '',
    parsed_json TEXT NOT NULL DEFAULT '{}',
    source_hash VARCHAR(128) NOT NULL,
    requires_review BOOLEAN NOT NULL DEFAULT FALSE,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ri_job_snapshot_user_hash UNIQUE (user_id, source_hash)
);
CREATE INDEX IF NOT EXISTS ix_ri_job_snapshots_user_id ON ri_job_snapshots (user_id);
CREATE INDEX IF NOT EXISTS ix_ri_job_snapshots_source_hash ON ri_job_snapshots (source_hash);
CREATE INDEX IF NOT EXISTS ix_ri_job_snapshot_user_created ON ri_job_snapshots (user_id, created_at);

CREATE TABLE IF NOT EXISTS ri_documents (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    document_type VARCHAR(20) NOT NULL,            -- RESUME | COVER_LETTER
    title VARCHAR(255) NOT NULL DEFAULT 'Untitled document',
    source_type VARCHAR(30) NOT NULL DEFAULT 'BUILDER',
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    parent_document_id INTEGER REFERENCES ri_documents(id),
    job_snapshot_id INTEGER REFERENCES ri_job_snapshots(id),
    opportunity_kind VARCHAR(20),
    opportunity_ref_id INTEGER,
    opportunity_title VARCHAR(400),
    template_key VARCHAR(80) NOT NULL DEFAULT 'modern_professional',
    accent_color VARCHAR(20) DEFAULT '#0F766E',
    content_json TEXT NOT NULL DEFAULT '{}',
    plain_text TEXT NOT NULL DEFAULT '',
    current_version_number INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    deleted_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ri_documents_user_id ON ri_documents (user_id);
CREATE INDEX IF NOT EXISTS ix_ri_documents_document_type ON ri_documents (document_type);
CREATE INDEX IF NOT EXISTS ix_ri_documents_status ON ri_documents (status);
CREATE INDEX IF NOT EXISTS ix_ri_documents_parent_document_id ON ri_documents (parent_document_id);
CREATE INDEX IF NOT EXISTS ix_ri_documents_job_snapshot_id ON ri_documents (job_snapshot_id);
CREATE INDEX IF NOT EXISTS ix_ri_documents_deleted_at ON ri_documents (deleted_at);
CREATE INDEX IF NOT EXISTS ix_ri_documents_user_type_deleted ON ri_documents (user_id, document_type, deleted_at);
CREATE INDEX IF NOT EXISTS ix_ri_documents_user_updated ON ri_documents (user_id, updated_at);

CREATE TABLE IF NOT EXISTS ri_uploads (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    document_id INTEGER REFERENCES ri_documents(id),
    filename VARCHAR(255) NOT NULL,
    content_type VARCHAR(120) NOT NULL,
    file_size INTEGER NOT NULL,
    content_hash VARCHAR(128) NOT NULL,
    storage_key VARCHAR(600) NOT NULL UNIQUE,
    extraction_method VARCHAR(80),
    extracted_text TEXT,
    parse_metadata_json TEXT NOT NULL DEFAULT '{}',
    deleted_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ri_uploads_user_id ON ri_uploads (user_id);
CREATE INDEX IF NOT EXISTS ix_ri_uploads_document_id ON ri_uploads (document_id);
CREATE INDEX IF NOT EXISTS ix_ri_uploads_content_hash ON ri_uploads (content_hash);
CREATE INDEX IF NOT EXISTS ix_ri_uploads_user_hash ON ri_uploads (user_id, content_hash);

CREATE TABLE IF NOT EXISTS ri_document_versions (
    id SERIAL PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES ri_documents(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    content_json TEXT NOT NULL DEFAULT '{}',
    plain_text TEXT NOT NULL DEFAULT '',
    change_source VARCHAR(40) NOT NULL DEFAULT 'EDIT',
    change_note VARCHAR(500),
    created_by_user_id INTEGER REFERENCES users(id),
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ri_document_version UNIQUE (document_id, version_number)
);
CREATE INDEX IF NOT EXISTS ix_ri_document_versions_document_id ON ri_document_versions (document_id);

CREATE TABLE IF NOT EXISTS ri_match_reports (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    document_id INTEGER NOT NULL REFERENCES ri_documents(id),
    document_version_number INTEGER NOT NULL DEFAULT 0,
    job_snapshot_id INTEGER NOT NULL REFERENCES ri_job_snapshots(id),
    overall_score FLOAT NOT NULL DEFAULT 0,
    band VARCHAR(30) NOT NULL DEFAULT 'needs_work',
    weights_json TEXT NOT NULL DEFAULT '{}',
    category_scores_json TEXT NOT NULL DEFAULT '{}',
    report_json TEXT NOT NULL DEFAULT '{}',
    engine_version VARCHAR(30) NOT NULL DEFAULT 'ts-rie-1.0',
    duration_ms INTEGER,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ri_match_reports_user_id ON ri_match_reports (user_id);
CREATE INDEX IF NOT EXISTS ix_ri_match_reports_document_id ON ri_match_reports (document_id);
CREATE INDEX IF NOT EXISTS ix_ri_match_reports_job_snapshot_id ON ri_match_reports (job_snapshot_id);
CREATE INDEX IF NOT EXISTS ix_ri_reports_user_created ON ri_match_reports (user_id, created_at);
CREATE INDEX IF NOT EXISTS ix_ri_reports_doc_job ON ri_match_reports (document_id, job_snapshot_id, created_at);

CREATE TABLE IF NOT EXISTS ri_optimization_sessions (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    document_id INTEGER NOT NULL REFERENCES ri_documents(id),
    job_snapshot_id INTEGER NOT NULL REFERENCES ri_job_snapshots(id),
    match_report_id INTEGER REFERENCES ri_match_reports(id),
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    weights_json TEXT NOT NULL DEFAULT '{}',
    exclude_keywords_json TEXT NOT NULL DEFAULT '[]',
    original_content_json TEXT NOT NULL DEFAULT '{}',
    original_plain_text TEXT NOT NULL DEFAULT '',
    working_content_json TEXT NOT NULL DEFAULT '{}',
    working_plain_text TEXT NOT NULL DEFAULT '',
    before_score FLOAT NOT NULL DEFAULT 0,
    after_score FLOAT NOT NULL DEFAULT 0,
    before_report_json TEXT NOT NULL DEFAULT '{}',
    after_report_json TEXT NOT NULL DEFAULT '{}',
    working_revision INTEGER NOT NULL DEFAULT 0,
    manual_edit_count INTEGER NOT NULL DEFAULT 0,
    committed_document_id INTEGER REFERENCES ri_documents(id),
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ri_optimization_sessions_user_id ON ri_optimization_sessions (user_id);
CREATE INDEX IF NOT EXISTS ix_ri_optimization_sessions_document_id ON ri_optimization_sessions (document_id);
CREATE INDEX IF NOT EXISTS ix_ri_optimization_sessions_job_snapshot_id ON ri_optimization_sessions (job_snapshot_id);
CREATE INDEX IF NOT EXISTS ix_ri_optimization_sessions_status ON ri_optimization_sessions (status);

CREATE TABLE IF NOT EXISTS ri_optimization_proposals (
    id SERIAL PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES ri_optimization_sessions(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    section_id VARCHAR(160),
    section_title VARCHAR(160),
    entry_id VARCHAR(160),
    target_path_json TEXT NOT NULL DEFAULT '{}',
    proposal_type VARCHAR(40) NOT NULL DEFAULT 'improve',
    title VARCHAR(255) NOT NULL DEFAULT '',
    what TEXT NOT NULL DEFAULT '',
    why TEXT NOT NULL DEFAULT '',
    where TEXT NOT NULL DEFAULT '',
    improve TEXT NOT NULL DEFAULT '',
    correction TEXT NOT NULL DEFAULT '',
    original_text TEXT NOT NULL DEFAULT '',
    proposed_text TEXT NOT NULL DEFAULT '',
    placeholders_json TEXT NOT NULL DEFAULT '[]',
    keywords_json TEXT NOT NULL DEFAULT '[]',
    status VARCHAR(20) NOT NULL DEFAULT 'PROPOSED',
    risk_level VARCHAR(20) NOT NULL DEFAULT 'low',
    source VARCHAR(20) NOT NULL DEFAULT 'DETERMINISTIC',
    stale BOOLEAN NOT NULL DEFAULT FALSE,
    applied_patch_json TEXT NOT NULL DEFAULT '{}',
    decided_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ri_optimization_proposals_session_id ON ri_optimization_proposals (session_id);
CREATE INDEX IF NOT EXISTS ix_ri_optimization_proposals_user_id ON ri_optimization_proposals (user_id);
CREATE INDEX IF NOT EXISTS ix_ri_optimization_proposals_status ON ri_optimization_proposals (status);
CREATE INDEX IF NOT EXISTS ix_ri_proposals_session_status ON ri_optimization_proposals (session_id, status);

CREATE TABLE IF NOT EXISTS ri_agent_contexts (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    conversation_id INTEGER NOT NULL DEFAULT 0,
    opportunity_kind VARCHAR(20),
    opportunity_ref_id INTEGER,
    job_snapshot_id INTEGER REFERENCES ri_job_snapshots(id),
    resume_document_id INTEGER REFERENCES ri_documents(id),
    resume_version_number INTEGER,
    match_report_id INTEGER REFERENCES ri_match_reports(id),
    optimization_session_id INTEGER REFERENCES ri_optimization_sessions(id),
    cover_letter_document_id INTEGER REFERENCES ri_documents(id),
    accepted_recommendations_json TEXT NOT NULL DEFAULT '[]',
    last_intent VARCHAR(60),
    working_payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ri_agent_context UNIQUE (user_id, conversation_id)
);
CREATE INDEX IF NOT EXISTS ix_ri_agent_contexts_user_id ON ri_agent_contexts (user_id);

CREATE TABLE IF NOT EXISTS ri_usage (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    feature VARCHAR(40) NOT NULL,
    period_key VARCHAR(10) NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_ri_usage_period UNIQUE (user_id, feature, period_key)
);
CREATE INDEX IF NOT EXISTS ix_ri_usage_user_id ON ri_usage (user_id);
