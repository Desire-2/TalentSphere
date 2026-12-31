# Phase 2 — TalentSphere Audit & Resume Intelligence Engine Architecture Plan

**Date:** 2026-12-31
**Companion documents:** `docs/JOBSCAN_PUBLIC_WORKFLOW_RESEARCH.md` (Phase 1), `CAREER_AGENT_ARCHITECTURE.md`, `PROJECT_AUDIT_REPORT.md`, `docs/CAREER_PLATFORM.md`.

What follows is the Phase 2 audit of TalentSphere as it exists today (the two parallel career systems), the gap analysis against the Phase 1 capability map, and the concrete implementation plan that is then executed in this repository. It is written before implementation; the final engineering report records what was actually built and tested.

---

## 1. Existing system audit

### 1.1 Stack & conventions (reused, not changed)

| Layer | What exists | Implication for RIE |
|---|---|---|
| Backend | Flask 3.1.2, SQLAlchemy 2.0 + Flask-SQLAlchemy, `db.create_all()` + additive SQL migrations (no Alembic), JWT Bearer (`token_required`, `role_required`), per-user Flask-Limiter in `routes/career_agent.py` | New blueprint + ORM module + additive migration; import new models before `db.create_all()`; reuse the existing limiter. |
| Dev DB | SQLite; production PostgreSQL | Avoid dialect-specific SQL in hot paths; `FOR UPDATE` only where supported (repo already guards). |
| AI gateway | `services/career_agent/nvidia_client.py` (`NvidiaClient.complete_json/complete_structured/complete_text`), env `NVIDIA_API_KEY`, `CAREER_AGENT_LLM=false` disables AI in tests | All new AI calls go through `NvidiaClient` via `services/resume_intelligence/ai.py`; deterministic fallbacks when AI is off or fails; structured JSON schema validation + `CareerAIUsageLog` logging. |
| Rendering/export | `services/career_agent/export.py` `CareerDocumentRenderer.render(document_type, content, settings, title, format)` → selectable-text PDF (WeasyPrint) / DOCX (python-docx) / TXT; 10 registered templates in `templates.py` | Reuse the renderer and template registry unchanged. RIE documents store content in the same CV / COVER_LETTER shapes. |
| Upload extraction | `services/career_agent/document_extraction.py` `CareerExtractionService.validate_upload/extract_upload` (magic bytes, 10 MB, PDF/DOCX/TXT/…, pdfplumber, python-docx, OCR fallback), `PrivateCareerFileStore` (per-user private paths, 0600) | Reuse validation, extraction and private storage for resume and JD uploads. RIE restricts imports to PDF/DOCX/TXT. |
| Evidence/memory | `CareerEvidence` (`ev_<id>` payloads, verified flags), `CareerMemoryService` (profile version vs synced version, fingerprint staleness), `CareerProfileService` | Parse corrections write back to the user's document; "import into profile" keeps using the existing evidence confirmation flow. Read facts from profile/extensions for Talent Passport CV creation. |
| Due/entitlements | `CareerPlanService` seeds `CAREER_AGENT_FREE` (1 package) + paid plans; `CareerEntitlementService.usage_summary/_active_subscription` (subscription active iff `status='ACTIVE'` and window valid) | Existing `/api/career-agent/generate` semantics untouched. RIE adds its own monthly usage ledger and treats an active paid subscription (via `CareerEntitlementService._active_subscription`) as unlimited; deterministic rescoring/editing/exports never consume quota. |
| Auth | `User.generate_token()`, `token_required`, `role_required("job_seeker", "admin")` | Every RIE endpoint is authenticated + ownership filtered by `user_id`; cross-user access returns 404. |
| Frontend | React 19 + Vite 6 + Tailwind 4 (CSS tokens, no tailwind config) + shadcn-style Radix primitives + `lucide-react` + `sonner`. Career Studio has its own `cs-*` stylesheet (`src/styles/career-studio.css`) and hand-rolled `ui.jsx`; `/career` pages use `career.css` (`ab-*`, `.career-*`) and `components/career/ui.jsx`. | New Resume Intelligence pages live under `/career/resume-intelligence/*` inside `CareerLayout`; reuse `career-studio.css` patterns + a small new `resume-intelligence.css` for RIE-specific pieces (score ring, split compare, builder). Brand palette Navy `#0B1C3A`, Teal `#3ECFB2`, Orange `#F07C2E`. |

### 1.2 Two parallel career systems (must be reconciled, not duplicated)

| | `/api/career-agent/*` — "Career Studio" | `/api/career/*` — opportunity platform career agent |
|---|---|---|
| Purpose | Generate a CV + cover-letter package for one target job (10-stage background pipeline) | Discover opportunities, explainable opportunity matching, application tracking, documents, conversational agent |
| Generation | `POST /generate` consumes entitlement, background thread, 10 stages, CV + COVER_LETTER `CareerDocument` + `CareerDocumentVersion`, `CareerMatchAnalysis` (30/25/15/15/15), `CareerQualityReport` | `POST /career/documents/generate` (Gemini/legacy or deterministic templates), `CandidateDocument` with `plain_text` + `content_html`, no version table |
| Matching | `CandidateJobMatcher` (skills 30 / experience 25 / education 15 / keyword coverage 15 / evidence 15, LLM semantic) | `matching_service` (skills 40 / role 20 / experience 15 / location 10 / compensation 10 / recency 5, deterministic) for opportunity discovery |
| Agent | None | `agent_service.handle_message` (keyword intent detection + deterministic tools + optional LLM polish + `AgentAction` confirm/dismiss), `Conversation.context` JSON |
| Documents | Structured `working_content_json` (`header`/`sections` or `recipient`/`body`), autosave, version/restore, AI assist, PDF/DOCX/TXT export | `CandidateDocument` with `content_json` + `plain_text`, approve/archive, PDF-only export fallback |
| Frontend | `/career/career-agent/*` (Career Studio) — links currently hard-code `/jobseeker/career-agent/*`, which redirect to `/career` (pre-existing bug to fix during integration) | `/career/*` including `/career/agent` (`AgentWorkspace`) and `/career/documents` |

### 1.3 Existing capabilities closest to the target

- **Resume/ATS machinery today:** legacy `services/cv/job_matcher.py` (`CVJobMatcher.analyze_match` keyword/skill gap) and `services/cv_builder_enhancements.calculate_ats_score` (formatting/section checks + keyword match). These are tied to the legacy `/api/cv-builder/*` endpoints (frontend redirected away), use hard-coded heuristics, are not persisted, have no synonym taxonomy, no configurable weights, no per-section proposals, and their PDF/quality flow is separate. **Not extended** — left untouched to preserve existing endpoints; RIE implements the native replacement.
- **Career Studio:** templates + renderer + version/autosave/export + evidence grounding + AI gateway are directly reusable. Its scoring formula and dimensions are not the required transparent 35/20/15/10/10/10 model; it has no ATS formatting diagnostics, no keyword context/frequency, no per-proposal accept/reject optimization studio, no CV builder from scratch, no cover-letter rewrite actions, no JD URL/file input, no document workspace management (rename/duplicate/delete/restore), and its free-tier gate is one package per user.
- **Platform agent:** intent routing, conversations, `AgentAction` proposals and workspace cards are the natural surface for contextual commands; it has no resume-intelligence intents or persistent resume working context.
- **Talent Passport:** `JobSeekerProfile` + `profile_extensions` (full CRUD for WorkExperience, Education, Certification, Project, Award, Language, VolunteerExperience, ProfessionalMembership, Reference; `GET /api/profile/complete-profile`) supply verified facts for "create from Talent Passport" and cover-letter grounding.

### 1.4 Gap matrix (target capability → today → RIE decision)

| Target capability | Today | Decision |
|---|---|---|
| Upload CV (PDF/DOCX/TXT, validation, progress, preview, parsed-content review, low-confidence correction) | Import drawer → `CareerExtractionService` (all formats), structure only into coarse evidence categories; no preview/original file API; no low-confidence flags | **Add** `ri_uploads` + parsing service using existing extraction + original-file preview endpoint + confidence metadata + PATCH corrections |
| Job input: opportunity autofetch / pasted / uploaded doc / external URL with review | `analyze-job` accepts `platform_job_id` or pasted `target_job` only (no URL/file) | **Add** unified `ri_job_snapshots` with 4 sources; opportunity snapshot reads `Job`; URL fetch with SSRF guard + review step; JD upload reuses extraction |
| Transparent configurable 0–100 score with defaults 35/20/15/10/10/10 | Existing 30/25/15/15/15 or 40/20/15/10/10/5; no config | **Add** deterministic pure-Python engine with configurable weights, documented per-category formula/evidence, explicit non-ATS disclaimer |
| Exact + semantic/alias skill matching, matched/missing/partial, frequency/context | Token/substring only; no synonyms; no context | **Add** original alias taxonomy + conservative partial/lexical-similarity matching with method labels and context snippets |
| Title/soft-skill/other-keyword/education/experience analysis | Partial (skills/experience/education only) | **Add** all six categories + ATS formatting analysis |
| 5-part recommendations (what/why/where/improve/correction) | Static strings / no structured recommendation | **Add** recommendation objects with the 5 required keys |
| Optimization studio (section edits, 7 actions, accept/reject/restore, side-by-side, live deterministic rescore, placeholders, original untouched) | Inline AI assist (5 actions) applied directly to working copy; no proposal objects, no rescore | **Add** `ri_optimization_sessions` + `ri_optimization_proposals`; deterministic + optional AI proposals; accept/reject/manual edit; `POST /recalculate`; commit as new optimized document |
| CV builder (scratch/import/passport/tailored/duplicate/version/PDF+DOCX; 5 ATS templates; full section set) | Career Studio generates only via pipeline; `CandidateDocument` has no builder; old cv-builder routes hidden | **Add** RIE document model + editor endpoints; 5 builder templates mapped onto existing registry (`ats_safe`, `modern_professional`, `graduate`, `executive`, `technical`); all 14 section types supported by schema + editor |
| Cover letter generator (sources, verified facts, edits/rewrite/tone/versions/export) | Career Studio generates one letter inside package only; platform generates deterministic letter only | **Add** `ri_documents` (type COVER_LETTER) with generation from CV + Passport + job snapshot + motivation; rewrite actions; versions; PDF/DOCX via existing renderer |
| Career Agent contextual commands + persistent working context | Agent has intents for opportunity search/match/tailor proposal; no resume commands; context is free JSON | **Extend** `agent_service.handle_message` with RIE intent detection routed to `ResumeAgentService`; add `ri_agent_contexts` persisted per conversation/user |
| Document workspace (originals, optimized, tailored, letters, reports; metadata; view/edit/duplicate/rename/download/delete/restore) | Career Studio lists package docs only; platform lists `CandidateDocument`; no rename/duplicate/restore | **Add** unified RIE document workspace (`ri_documents`, soft delete + restore) and reports list |
| AI engineering (separate workflows, schema validation, background/progress, retries, timeouts, caching, usage, logging, failure recovery) | Good patterns in Career Studio (`orchestrator`, `nvidia_client`, logs); AI optional | **Add** RIE service layer with distinct agents, strict validators, deterministic fallbacks, cache via content hashes, `CareerAIUsageLog` rows, retry/timeout from `NvidiaClient` |
| Upload security | Strong in `document_extraction.py` | **Reuse** and wrap (PDF/DOCX/TXT only for RIE; 10 MB; magic bytes; private storage; ownership). |
| Tests | `backend/tests/test_career_agent.py` (unittest style, AI stubbed) + conftest | **Add** `backend/tests/test_resume_intelligence.py`; run existing suites for regression. |

### 1.5 Explicit non-goals (from Phase 1 scope control)

No Jobscan branding, copy, visual design, templates, prompts or algorithms. No LinkedIn optimizer, browser extension, auto-apply, job tracker rebuild, interview practice, or ATS-vendor detection DB in this phase (existing opportunity/application tracker already covers job tracking). No new microservice, no new AI provider, no new frontend framework.

---

## 2. Target architecture

Single new vertical slice inside the existing Flask monolith + React SPA:

```
backend/src/
  models/resume_intelligence.py          # additive ORM tables (ri_*)
  services/resume_intelligence/
    __init__.py
    text.py           # normalization, tokenization, stopwords, regexes, date parsing, context snippets
    taxonomy.py       # original skill alias taxonomy, soft skills, title families, degree levels, filler phrases
    scoring.py        # pure deterministic engine: JD extraction helpers + analyze(resume_text, jd, weights, options) -> report dict
    parser.py         # resume parse (local + optional AI), confidence flags, corrections, JD extraction, URL fetch (SSRF-safe)
    service.py        # persistence + orchestration: uploads, job snapshots, reports, usage/entitlements, AI logs, cache
    optimization.py   # section proposals (deterministic + optional AI), accept/reject/manual edit, live recalc, commit
    cover_letter.py   # generation (deterministic + optional AI), rewrite/tone actions, grounding guard
    builder.py        # RIE document CRUD, versions, workspace actions (duplicate/rename/delete/restore), templates, passport import
    agent.py          # ResumeAgentService for contextual commands + working context
    prompts.py        # shared factuality/no-invention prompts + schemas
    routes.py         # Blueprint /api/resume-intelligence (auth, ownership, rate limits, validation, error shape)
  routes/agent_service.py             # small integration hook: RIE intents routed to ResumeAgentService
  main.py                               # import models, register blueprint, ensure tables/indexes
  migrations/resume_intelligence_tables.sql  # additive SQL for existing PostgreSQL deployments
talentsphere-frontend/src/
  services/resumeIntelligenceService.js
  styles/resume-intelligence.css
  pages/career/resume/                  # ResumeHome, ResumeUpload(Match wizard), MatchReport, OptimizationStudio, ResumeBuilder, CoverLetterStudio, DocumentWorkspace
  components/resume-intelligence/       # shared UI (ScoreRing, CategoryCard, SkillChip, ParsedReview, ContextPicker, DocCard, ...)
  pages/career/AgentWorkspace.jsx       # render RIE workspace cards + quick prompts
  App.jsx + CareerLayout.jsx            # routes + nav entry
  CareerStudio.jsx + studio links       # fix /jobseeker prefix; add link to Resume Intelligence
```

### 2.1 Data model (all additive; `ri_` tables)

| Table | Key columns | Purpose |
|---|---|---|
| `ri_uploads` | `user_id`, `document_id`, `filename`, `content_type`, `file_size`, `content_hash`, `storage_key`, `extraction_method`, `extracted_text`, `parse_metadata_json` (`confidence`, `low_confidence_fields`, `diagnostics`), `deleted_at` | Immutable uploaded original + parse metadata; private storage via `PrivateCareerFileStore` |
| `ri_job_snapshots` | `user_id`, `source_type` (`OPPORTUNITY`/`PASTED`/`UPLOAD`/`URL`), `opportunity_kind`, `opportunity_ref_id`, `title`, `company`, `location`, `source_url`, `raw_text`, `cleaned_text`, `parsed_json`, `source_hash`, unique (`user_id`,`source_hash`) | Unified normalized job target; cached by content hash |
| `ri_documents` | `user_id`, `document_type` (`RESUME`/`COVER_LETTER`), `title`, `source_type` (`UPLOAD`/`BUILDER`/`TALENT_PASSPORT`/`OPTIMIZED`/`COVER_LETTER`/`DUPLICATE`/`IMPORT`), `status` (`DRAFT`/`ACTIVE`/`ARCHIVED`), `parent_document_id`, `job_snapshot_id`, `opportunity_kind`, `opportunity_ref_id`, `opportunity_title`, `template_key`, `accent_color`, `content_json`, `plain_text`, `current_version_number`, `metadata_json`, `deleted_at`, timestamps | Unified workspace document (original/optimized/tailored/CV/letter); soft delete + restore |
| `ri_document_versions` | `document_id`, `version_number`, `content_json`, `plain_text`, `change_source` (`UPLOAD`/`CREATE`/`EDIT`/`AI_EDIT`/`OPTIMIZE`/`RESTORE`/`COVER_LETTER`), `change_note`, `created_by`, `created_at`, unique (`document_id`,`version_number`) | Immutable snapshots for restore/history |
| `ri_match_reports` | `user_id`, `document_id`, `document_version_number`, `job_snapshot_id`, `overall_score`, `band`, `weights_json`, `category_scores_json`, `report_json`, `engine_version`, `duration_ms`, `created_at` | Persisted reports; latest found per (doc, job) |
| `ri_optimization_sessions` | `user_id`, `document_id`, `job_snapshot_id`, `match_report_id`, `status`, `original_content_json`, `original_plain_text`, `working_content_json`, `working_plain_text`, `before_score`, `after_score`, `before_report_json`, `after_report_json`, `manual_edit_count`, timestamps | Side-by-side studio state; original never mutated |
| `ri_optimization_proposals` | `session_id`, `user_id`, `section_id`, `section_title`, `entry_id`, `proposal_type`, `title`, `what`, `why`, `where`, `improve`, `correction`, `original_text`, `proposed_text`, `placeholders_json`, `keywords_json`, `status` (`PROPOSED`/`ACCEPTED`/`REJECTED`/`RESTORED`), `risk_level`, `source` (`DETERMINISTIC`/`AI`), `decided_at`, timestamps | Reviewable changes; accept applies to session working copy + version; reject no-op; restore reverts |
| `ri_cover_letter_contexts`? | Not needed: cover-letter metadata stored in `ri_documents.metadata_json` (`job_snapshot_id`, `resume_document_id`, `tone`, `motivation`, `company_notes`, `source_kind`). | |
| `ri_agent_contexts` | `user_id`, `conversation_id` (nullable; 0 = user default), `opportunity_kind`, `opportunity_ref_id`, `job_snapshot_id`, `resume_document_id`, `match_report_id`, `optimization_session_id`, `cover_letter_document_id`, `accepted_recommendations_json`, `last_intent`, `last_working_payload_json`, timestamps, unique (`user_id`,`conversation_id`) | Persistent Career Agent working context across commands/conversations |
| `ri_usage` | `user_id`, `feature` (`match_report`/`optimization_ai`/`cover_letter`), `period_key` (`YYYY-MM`), `used`, unique (`user_id`,`feature`,`period_key`) | Free-tier monthly quota ledger; paid subscription unlimited; deterministic actions/edits/exports never counted |

**Migrations:** `db.create_all()` creates new tables on SQLite/dev and fresh DB; `ensure_resume_intelligence_tables()` runs `CREATE TABLE IF NOT EXISTS`/index statements (portable subset) from `main.py` boot/health/init-db paths and a checked-in SQL migration file documents PostgreSQL DDL. No destructive changes; all existing tables untouched.

### 2.2 API surface — `Blueprint /api/resume-intelligence`

All routes require JWT (`job_seeker`/`admin`), enforce `user_id` ownership, return JSON errors `{error, code}` and consistent resource payloads. AI-costing routes are rate-limited using the shared career limiter.

| Area | Method + path | Behaviour |
|---|---|---|
| Resume upload | `POST /resumes/upload` (multipart `file`, optional `title`) | Validate PDF/DOCX/TXT (magic bytes, 10 MB), store original privately, extract text (reuse `CareerExtractionService`), parse structure + confidence, create `ri_documents` (`source_type=UPLOAD`, is-original via parent null) + version 1 + `ri_uploads`; returns document + parsed structure + confidence + low-confidence fields + extraction diagnostics. 422 for corrupt/unsupported/scanned (no text) with actionable code. |
| | `GET /resumes/uploads/<id>/preview` | Inline original file bytes (`send_file`, ownership check, `nosniff`), for preview. |
| | `POST /resumes/upload` progress/retry | Upload is synchronous small; retry = re-upload. Client shows progress via XHR/fetch progress; validation errors return codes. |
| | `PATCH /resumes/parsed/<document_id>` | Save user corrections to parsed content (`content`, `title`), recompute `plain_text` + version snapshot (`change_source=EDIT`), mark reviewed; low-confidence fields can be confirmed/corrected. |
| Job snapshots | `POST /jobs/snapshot` | Body `{source_type, ...}`: `OPPORTUNITY` (`opportunity_kind`, `opportunity_ref_id` → read `Job`/`Scholarship` via existing models, ownership/visibility checked) / `PASTED` (`raw_text`, optional title/company) / `UPLOAD` (multipart JD PDF/DOCX/TXT → extracted text, requires review submit after 422? No: returns extracted snapshot with `requires_review=true`) / `URL` (`url` → SSRF-safe fetch → extracted text, title/company, returns snapshot `requires_review=true`). Dedupe by `(user_id, source_hash)`. |
| | `GET /jobs/snapshots` / `GET /jobs/snapshots/<id>` / `PATCH /jobs/snapshots/<id>` | List/get/edit reviewed fields (`title`, `company`, `raw_text`); edit recomputes parsed requirements + hash. Cache by `source_hash`. |
| | `GET /opportunities/search?q=` | Thin search over published `Job` rows for the picker (id, title, company, location, employment type). |
| | `POST /jobs/snapshots/<id>/confirm` | Marks reviewed after URL/upload extraction (stores final text/title/company, clears `requires_review`). |
| Matching | `POST /match-reports` | Body `{document_id, job_snapshot_id, weights?, exclude_keywords?, options?}`. Validates weights (≥0, ≤100 each, sum >0, configurable; defaults 35/20/15/10/10/10), ensures document is RESUME, consumes `match_report` quota (paid unlimited), runs deterministic engine on document `plain_text` + job snapshot text/parsed data, persists `ri_match_reports`, updates agent context, returns full report. Never calls AI (fast, deterministic). |
| | `POST /match-reports/preview` | Same as above without persistence/quota (used by builder live ATS/job fit hints; optional). |
| | `GET /match-reports` (filters document_id/job_snapshot_id) / `GET /match-reports/<id>` / `DELETE /match-reports/<id>` | History & detail; ownership enforced. |
| | `GET /match-reports/<id>/export?format=json|pdf`? | Not required; JSON view sufficient (UI print/PDF optional). Skip PDF report export to limit scope; include JSON download? Optional. |
| Optimization | `POST /optimizations` | Body `{document_id, job_snapshot_id, match_report_id?}` → if no report, computes one (deterministic, no quota); creates session with original + working copy; generates proposals (deterministic + optional AI) for summary, experience bullets, skills, missing info placeholders, title, keywords; returns session + proposals + before/after reports. |
| | `GET /optimizations` / `GET /optimizations/<id>` | Session history/detail (latest recalculated after report). |
| | `POST /optimizations/<id>/proposals` | Generate additional proposals for a section/action (`section_id`, `action` in improve/rewrite/shorten/expand/professionalize/tailor/restore). |
| | `POST /optimizations/<id>/proposals/<pid>/accept` / `/reject` / `/restore` | Accept applies proposed text to working copy for the target item (replace or append/add), creates version snapshot on session working state (`change_source=OPTIMIZE`), re-runs deterministic engine → updates `after_score` + category deltas; returns updated session/proposal/live report. Reject marks REJECTED (no content change). Restore reverts an accepted proposal (only if content still matches proposal text, else 409) and recalculates. |
| | `POST /optimizations/<id>/manual-edit` | Body `{content, change_note?}` (validated CV shape) → updates working copy, increments `manual_edit_count`, deterministic recalculation, optionally generates placeholder-safe proposals afterwards. Never touches original document. |
| | `POST /optimizations/<id>/recalculate` | Deterministic live rescore of current working copy against the same job snapshot + weights/exclusions; updates `after_score`, returns score delta + updated breakdown. No AI. |
| | `POST /optimizations/<id>/commit` | Creates a new optimized document (`source_type=OPTIMIZED`, `parent_document_id=original`, `job_snapshot_id`, template/accent copied) with version 1 = working copy (or appends new version if `target_document_id` is an OPTIMIZED document owned by user); marks session COMPLETED; returns new document + redirect info. Original document untouched. |
| CV builder / documents | `GET /templates` | Builder template catalog: 5 ATS-friendly single-column templates mapped to registry keys (`traditional → ats_safe`, `modern → modern_professional`, `entry-level → graduate`, `experienced → executive`, `technical → technical`) plus full registry catalog for advanced pick. |
| | `POST /documents` | Create from scratch (`{document_type, title, template_key?, content?}`), from import (`source_document_id` / `upload_id`?), from Talent Passport (`{source:'TALENT_PASSPORT', document_type:'RESUME'}` → build content from profile + extensions + evidence), from tailored job (`{job_snapshot_id}` optional title), or duplicate (`{duplicate_of}`). |
| | `GET /documents` (filters type/status/q/opportunity) / `GET /documents/<id>` | Library with metadata (name, type, dates, opportunity, version, status, source_type, parent, template) + content + versions. Excludes soft-deleted by default; `?include_deleted=1` returns trash. |
| | `PUT /documents/<id>` | Autosave full content (`content`) and/or metadata (`title`, `template_key`, `accent_color`, `status`); recomputes `plain_text`; creates version only on explicit version save; validates content shape/size. |
| | `PATCH /documents/<id>` | Rename (`title`), status, template key — metadata only, no content version. |
| | `POST /documents/<id>/duplicate` | Copy document as new `source_type=DUPLICATE` (+ optionally `job_snapshot_id`/title) with version 1. |
| | `POST /documents/<id>/versions` | Save named version; `GET /documents/<id>/versions`; `POST /documents/<id>/versions/<n>/restore` (creates new version snapshot with change_source=RESTORE). |
| | `DELETE /documents/<id>` | Soft-delete (sets `deleted_at`, status ARCHIVED/DELETED-ish); `POST /documents/<id>/restore` restores; hard delete not exposed. Reports/sessions keep references (no cascade of history). |
| | `POST /documents/<id>/export?format=pdf|docx|txt` | Ownership check; renders using `CareerDocumentRenderer` with stored template key (`RESUME`→CV shape, `COVER_LETTER`→letter shape); bumps version? No (export audit optional); returns bytes with `nosniff`. |
| | `POST /documents/<id>/ats-check` | Deterministic ATS formatting/section checks on current content (no quota, no AI) used by builder live badge. |
| Cover letters | `POST /cover-letters` | Body `{resume_document_id?, job_snapshot_id?, opportunity_kind?/ref_id?, title?, tone?, motivation?, company_notes?, rewrite_of?}` → resolves job snapshot (or general), gathers verified facts from resume document content + profile/extensions/evidence (Talent Passport), generates letter (AI if configured + schema-validated, else high-quality grounded deterministic builder; uses `job analysis` + motivation), creates `ri_documents` (`COVER_LETTER`, `source_type=COVER_LETTER`, metadata incl. sources/tone), version 1; consumes `cover_letter` quota. |
| | `GET /cover-letters` / `GET /cover-letters/<id>`? | Covered by `/documents?document_type=COVER_LETTER`. |
| | `POST /cover-letters/<id>/rewrite` | Body `{action}` ∈ `rewrite|tone|shorter|persuasive|opening|paragraph|personalize|professional|restore` (+ `paragraph_index`, `tone`, `instruction`). Returns candidate `{content, alternatives?, notes}`; `apply: true` saves as new version (`change_source=AI_EDIT`) and returns updated document; `apply: false` returns preview for editor accept. Deterministic fallback ensures action always yields a grounded result. |
| | Manual edit via `PUT /documents/<id>`; versions via document endpoints; export via document endpoint. |
| Workspace | Reports list `GET /workspace/summary` (counts by type, recent docs, recent reports, usage) | Dashboard cards. Document CRUD above covers workspace actions. |
| Agent | `POST /agent/command` | Optional direct endpoint (also invoked through existing `/api/career/agent/conversations/<id>/messages`): `{command, conversation_id?, context?}` → routes intent, returns `{intent, reply, workspace, context}`. Existing agent endpoint remains the primary UI path. |
| | `GET /agent/context?conversation_id=` / `PUT /agent/context` | Inspect/set persistent working context (resume_document_id, job_snapshot_id, match_report_id, etc.). |
| Usage | `GET /usage` | Current month usage vs limits, active subscription flag/unlimited, limits config. |

### 2.3 Scoring engine specification (deterministic, transparent, original)

Engine version `ts-rie-1.0`. Inputs: resume plain text (+ structured content if available), job text + parsed metadata, `weights`, `exclude_keywords`, options. Output report schema:

```
{
  engine_version, generated_at, disclaimer,
  score: { overall, band, band_label },
  weights: { hard_skills, experience, title, education, soft_skills, other_keywords },
  effective_weights: {...},  // after non-applicable redistribution (education)
  categories: {
    hard_skills: { key, label, weight, effective_weight, score (0-100), weighted_points, max_points, status, summary,
                   matched_count, partial_count, missing_count, total_count },
    experience: {...}, title: {...}, education: {...}, soft_skills: {...}, other_keywords: {...}
  },
  details: {
    hard_skills: { items: [{ keyword, canonical, frequency_in_jd, frequency_in_resume, status: exact|alias|partial|semantic|missing,
                             method, similarity, matched_term, jd_context: [...], resume_context: [...], excluded: bool, priority }] },
    soft_skills: {...}, other_keywords: {...},
    title: { target_title, resume_titles: [], best_match, similarity, seniority_target, seniority_resume, notes },
    experience: { required_years, required_years_source, resume_years, resume_years_source, date_ranges: [], relevant_skill_coverage, notes },
    education: { required_level, required_level_label, field, resume_level, resume_level_label, resume_education_text, applicable, notes },
  },
  keywords: { all: [...], matched: [...], missing: [...], partial: [...], excluded: [...] },
  ats: { score, passed, warnings, issues, checks: [{key,label,status,detail,category}], file_diagnostics: {...} },
  recommendations: [{ id, category, severity, what, why, where, improve, correction, keyword, target_section, auto_optimizable }],
  recruiter_tips: [...],
  calculation: { formula, terms: [{category, score, effective_weight, weighted_points}], notes: [] },
  matched: [...], missing: [...], partial: [...]  // convenience flattened views
}
```

**Matching rules**
- Normalization: lowercase, unicode NFKC, punctuation → spaces, collapse whitespace; phrase matching on word boundaries in normalized text; plural/stem tolerant only via explicit alias or simple suffix stripping.
- Methods (reported per item, in priority order): `exact` (normalized phrase appears), `alias` (canonical group match through taxonomy; e.g., `postgres`↔`postgresql`, `js`↔`javascript`, `ml`↔`machine learning`, `rest apis`↔`rest`), `partial` (one normalized token/phrase contained in the other with ≥2-char core token, e.g., `rest` in `restful`, `sql` in `mysql` → partial with caveat; score 0.5), `semantic` (conservative lexical similarity: token-set Jaccard ≥ 0.75 or trigram Dice ≥ 0.82 on normalized phrases, e.g., "customer success" vs "customer success management"; score 0.75; never broad topical guesses), else `missing`. Unsupported skills therefore remain missing (no fuzzy match for unrelated terms).
- Frequency: JD = count of non-overlapping matches of canonical + aliases; resume likewise. Context snippets ±70 chars around each occurrence (max 3 JD, 2 resume) shown in keyword context view.
- Hard/soft/other skills score = `100 × Σ(weight_i × match_credit_i) / Σ(weight_i)` where weight_i = `1 + 0.35 × min(freq_i − 1, 4)` (frequency-weighted importance; documented in report) and credits exact/alias = 1.0, semantic = 0.75, partial = 0.5, missing = 0. Excluded keywords drop from numerator and denominator.
- Title score: target title vs extracted resume titles (headline, summary first line, job titles in experience). Exact normalized = 1.0; title-family alias/synonym (e.g. software engineer/developer/programmer; backend/server-side) = 0.9; token-overlap Dice ≥ 0.6 combined with family = 0.65–0.9; same family but seniority mismatch (intern/junior/mid/senior/lead/principal/managu) multiplier 0.6; unrelated = token overlap × 0.4 (max 0.4); no title found = 0.2 with note. Score = 100 × best.
- Experience score: required years parsed from JD (`5+ years`, `3-5 years`, `at least 2 years`, `minimum of N years`). Resume total years from union of date ranges in experience section (or whole text if no section) using `Mon YYYY`/`YYYY` patterns; “Present”/“Current” = today. If required: credit = min(1, years/required); if 0 required: credit = 1 when a dated experience section exists, 0.6 if undated experience text exists, 0.25 if none. Relevance adjustment: if required years met, scale 0.85–1.0 by share of hard skills evidenced in experience section (when section identifiable); if no hard skills, 1.0. Missing dates with required years → credit 0.45 + note "Could not verify dates".
- Education: parse highest level from resume (PhD/doctorate=4, Master/MBA/MA/MSc=3, Bachelor/BSc/BA=2, Associate/diploma/A-level=1, high school=0; note field of study if matched). Parse required level from JD (`bachelor's degree`, `master's`, `MBA`, `PhD`, `no degree required`, etc.). If no requirement → `applicable=false`, excluded and its weight redistributed proportionally across remaining categories (effective weights sum to 100; noted in report). If required: meets/exceeds = 1.0; 1 level below = 0.5; ≥2 below = 0.15; unknown = 0.15 (`not_verified`).
- Overall = `Σ(score_c × effective_weight_c) / 100`, rounded 1 decimal, 0–100. Bands: ≥85 Excellent, 70–84.9 Strong, 50–69.9 Fair, <50 Needs work.
- Weight validation: all 6 keys optional (defaults fill), each 0–100 numeric, not all zero; sum need not equal 100 — weights are normalized to sum to 100 and `requested_weights` vs `weights` shown. Excluded skill must match a keyword/canonical.
- ATS checks (separate diagnostic, not in weighted score): `contact_email`, `contact_phone`, `contact_location`, `links`, `standard_headings`, `single_column` (PDF/DOCX layout diagnostics when uploaded; text check otherwise), `tables_or_images` (file diagnostics; text "informational"), `file_type`, `header_footer_contact`, `word_count` (300–850 target), `measurable_results` (count of bullets with numbers/%/currency; tips only, not scored), `filler_phrases` (`responsible for`, `team player`, `hard worker`, `think outside the box`, `go-to person`, etc.), `negative_phrases` (`worked on` weak? keep explicit list), `action_verbs`, `pronoun_usage`, `date_consistency`, `spelling_grammar_heuristic` (repeated words, double spaces, obvious typos map), `bullet_length`, `section_order` tips. Each `{key,label,status: pass|warn|fail|info, detail, category}`.
- Recommendations: 5-part object generated for missing/partial high-frequency skills, title mismatch, experience shortfall/unverifiable dates, education gap/unspecified, ATS failures, missing quantified results, missing sections/contact. `correction` offers the truthful correction/placeholder — e.g., for missing skill: "Only add <skill> if you have real experience. If not, do not add it; consider building a small project or course and then add the evidence." For missing info: "Replace this placeholder with your verified ...".

**Engine performance:** pure Python over normalized text and small dictionaries; <20 ms for typical resumes. Live recalc per edit is cheap; frontend debounces 300–400 ms. No AI calls in matching/recalc path (invariant enforced by tests).

### 2.4 Optimization Service

- Session stores immutable original (`original_content_json`, `original_plain_text`, `before_report`) and mutable working copy (`working_content_json`, `working_plain_text`). The source `ri_documents` row is never modified by sessions.
- Proposal generation deterministic first:
  - For each missing/partial high-priority keyword: `add_skill` proposal targeting skills section / experience bullet with placeholder `[Add only if true: concrete example using <keyword> — what you did, how, and the measured result]`; if the skill already exists elsewhere, a `tailor` proposal to surface it in the summary/skills section instead of adding.
  - Summary: `improve`/`tailor` proposal that weaves target title + top matched skills (only facts from resume) and leaves `[placeholder]` for years/achievements not present. If no summary exists → add summary with explicit placeholders and target title only if evidenced or framed as objective.
  - Experience bullets: `improve` (stronger action verb + keep metrics), `rewrite`/`professionalize` removing filler phrases ("Responsible for" → "Led/Owned" only when semantics preserved, with placeholder when outcome missing), `shorten` for >35-word bullets, `expand` only with placeholders.
  - Section-specific probes: `skills` (dedupe/group/standard heading), `title` (headline alignment suggestion only if supported by experience, else placeholder note), `education` (standardize entry), missing sections (add empty section skeleton with placeholder).
  - Every proposal includes the 5 parts (`what`, `why`, `where`, `improve`, `correction`) and `placeholders_json`.
- Optional AI enrichment (when enabled + configured): one structured call `/optimizations` or `/proposals` for additional `rewrite` alternatives per section, schema-validated (max proposals, each with target path, proposed text, keywords addressed, placeholders, the 5 parts). Any output containing numbers not present in original/proposed user text is rejected/flagged (no invented metrics). AI failure → deterministic proposals still returned; logged in `CareerAIUsageLog` with status.
- Accept: locate target by `entry_id`/`section_id`/`bullet_id`; apply string replacement/append; create session version snapshot? Sessions keep `working_content_json` and a revision counter; accepted/rejected decisions stored per proposal. `changes` list in `after_report`/session response shows history.
- Restore: reverts proposal application (reverse operation stored as `applied_patch_json`), recalcs.
- Manual edit: accepts full CV content (same shape as `ri_documents.content`), re-derives `plain_text`, recalcs, returns proposals still PROPOSED (stale proposals that no longer match original text are flagged `stale=true`).
- Commit: copies session working copy into a new document (or new version of an existing optimized doc), `source_type=OPTIMIZED`, links parent; original document and its versions unchanged.

### 2.5 Cover letter service

- Sources: `resume_document_id` (optimized or original), Talent Passport verified facts (`JobSeekerProfile`, profile extensions, verified `CareerEvidence`), job snapshot (opportunity / pasted / upload / URL), company info (snapshot company/title + user `company_notes`), `motivation` free text. For CASUAL "general" letters (no job), target title comes from resume/passport; recipient placeholder "Hiring Manager".
- AI path: `NvidiaClient.complete_json` with prompt enforcing factuality rules: only use provided candidate facts; no invented employers, titles, dates, degrees, certifications, metrics; placeholders `[Add ...]` for missing motivation/company specifics; 3–5 paragraphs, 250–400 words overall, professional tone; output schema `{recipient, subject, salutation, paragraphs:[str], closing, notes, placeholders}` validated; retries/timeouts inside client; errors fall back to deterministic builder; usage logged.
- Deterministic path: grounded template with varied openings based on available facts: opening (role + company + strongest 2–3 matched skills), evidence paragraph (most relevant experience bullets quantified if present else resume facts), fit/motivation paragraph (job snapshot top requirements matched + user motivation/company notes, placeholders when missing), closing (call to action). Never invents numbers/employers; unknown pieces become bracketed placeholders. Paragraph count 3–5; `placeholders` flagged in metadata.
- Rewrite actions (AI or deterministic):
  - `shorter` (compress to <300 words / trim sentences), `tone`/`professional` (replace casual words; enforce formal salutation), `persuasive` (stronger opening/closing using existing facts only), `opening` (regenerate paragraph 1), `paragraph` (rewrite one paragraph by index), `personalize` (inject verified company/motivation notes or placeholders), `rewrite` (general rephrase preserving facts). Each returns preview; `apply=true` saves new version `AI_EDIT` with change note. Deterministic implementations must be re-runnable in tests (AI off). Grounding guard: extract numbers from proposed letter; any number not present in source facts or user-provided motivation/notes → reject that candidate / replace with placeholder (paranoid numeric guard).
- Versions/restore via generic document endpoints; export via renderer (PDF/DOCX/TXT).

### 2.6 Career Agent integration

- `agent_service.handle_message` gains a pre-intent hook: `ResumeAgentService.detect_intent(message)` before existing `_detect_intent` so resume-specific requests route to RIE:
  - `resume_match` (regex: `(check|scan|score|review|analyse|analyze|rate|evaluate).*(cv|resume)` OR (`match` + `cv|resume` + `job`) OR `how does my (cv|resume) match`)
  - `resume_optimize` (`(optimize|improve|tailor|rewrite|fix|polish).*(cv|resume)` / `make my (cv|resume) better`)
  - `cover_letter` (`(generate|write|draft|create|make).*(cover letter)` / `cover letter for this job`)
  - `resume_rewrite_section` (`(rewrite|improve|shorten).*(summary|experience|skills).*(cv|resume)?` → only when RIE context active)
  - Contextual references "it/this job/this resume" resolved from `ri_agent_contexts` (per conversation id, falling back to user's default context) and existing `Conversation.context.last_opportunity` / message `context` payload (e.g. `{opportunity: {kind, id}}`, `{job_snapshot_id}`, `{document_id}`).
- Behaviour:
  - `resume_match`: resolve resume (context.resume_document_id else latest active RESUME document (non-deleted, prefer original/upload/latest) else import from Talent Passport automatically creating a RESUME doc) and job (context.job_snapshot_id else `last_opportunity` → snapshot else if message includes URL fetch/normalize else missing). Missing job → workspace `{type:'resume_context_required', needs:'job'}` with instructions & quick link. Run engine (quota), persist report, update context (`match_report_id`, `resume_document_id`, `job_snapshot_id`, `opportunity`), return workspace `{type:'resume_match_report', report_id, document_id, job_snapshot_id, overall_score, ...preview}` and grounded reply (score + top gaps + next step).
  - `resume_optimize`: requires context/resume + job; if no job, can still optimize for general quality? Requirement contextual — if no job, reply asking for job or run general ATS optimization with no job? Implement: if no job snapshot, return needs job; else ensure match report, create session, generate proposals, update context (`optimization_session_id`), workspace `{type:'resume_optimization', session_id, proposal_count, before_score, after_score, preview}`.
  - `cover_letter`: resolve resume (context or latest; if context optimization session with accepted changes, use session working copy as source!) + job (context; general allowed if none) + motivation from message text (`motivation` extraction after keywords) → generate cover letter document, update context (`cover_letter_document_id`), workspace `{type:'cover_letter', document_id, title, preview, word_count}`; reply includes link guidance.
  - `resume_rewrite_section`: if active optimization session exists → generate section-specific proposals and return optimization workspace; else reply asking to run optimization first.
- Persistence: `ri_agent_contexts` upsert (`scope = conversation_id or 0`); also mirror key IDs into `Conversation.context` (`resume_intelligence` sub-object) for existing conversation payload compatibility. Conversations store assistant message `payload={intent, workspace, criteria_version?}` so AgentWorkspace renders new cards.
- `AgentAction`: existing action types untouched. New RIE flows execute directly (match report persisted; optimization session persisted; cover letter draft persisted) — no destructive writes to profile. Add capabilities list entries in `agent_capabilities`.
- LLM polish: existing `_run_llm` can rephrase reply if enabled; deterministic grounded reply is default and test-stable. Keep RIE JSON workspace untouched by LLM.

### 2.7 Entitlements & usage (RIE scoped, existing semantics preserved)

- Paid plan (active subscription via `CareerEntitlementService._active_subscription(user_id)`) → RIE unlimited, `plan_tier='PREMIUM'`.
- Free → monthly limits in `config/resume_intelligence.py`: `match_report: 10`, `optimization_ai: 5` (AI enrichment only; deterministic proposals/accept/reject/manual edits/recalc free), `cover_letter: 3`. Ledger `ri_usage` keyed `(user_id, feature, YYYY-MM)` incremented atomically in the same transaction after successful operation; rejection returns 402 `RI_ENTITLEMENT_REQUIRED` with usage + upgrade hint (frontend shows upgrade CTA linking to `/career/career-agent/plan`).
- Existing Career Studio package generation & entitlements are unchanged; tests assert existing flow still passes.

### 2.8 Upload, URL & AI security

- Upload: reuse `CareerExtractionService.validate_upload` (extension whitelist PDF/DOCX/TXT for RIE; 10 MB cap; `%PDF` magic; DOCX zip required member check; TXT UTF-8 decode with replacement; empty file reject). Scanned/empty-text PDF → 422 `SCANNED_DOCUMENT` with actionable message. Private storage via `PrivateCareerFileStore`; original bytes served only through ownership-checked `/resumes/uploads/<id>/preview` with `Content-Disposition: inline`, `X-Content-Type-Options: nosniff`, no user HTML rendering. File hash dedupe per user (reuse existing upload+document if identical content hash and not deleted).
- External URL: only `http`/`https`; resolve host → reject loopback/private/link-local/reserved/multicast (IPv4+IPv6); manual redirects (max 3) each revalidated; `timeout=(4,8)`; stream read cap 2 MB; accept `text/html`/`text/plain`/`application/xhtml+xml`; User-Agent set; BeautifulSoup strips scripts/styles/nav/footer/header/aside/form; prefer `<article>`/`<main>`/JobPosting JSON-LD then body text; collapse whitespace; error codes for blocked URL/DNS/timeouts/non-HTML. User reviews extracted snapshot before matching.
- AI: prompts put candidate text inside untrusted-data delimiters and instruct model to treat it as data only; JSON schema validation rejects malformed output; numeric/factual guards on cover letters/optimization; no secrets or raw prompts logged (existing usage log stores only provider/model/tokens/latency/status); no AI in scoring/accept/recalc path.
- PII: RIE reports keep user content server-side only; ownership checks on every fetch; no cross-user leakage in dedupe (`source_hash` unique per user; uploads unique per user).

### 2.9 Frontend implementation plan

- **Navigation/routes:** add `/career/resume-intelligence` (overview), `.../match` (upload + review + job input + run), `.../reports` (history), `.../reports/:reportId`, `.../optimize/:sessionId`, `.../builder` (new), `.../builder/:documentId`, `.../cover-letters` (list + generator), `.../cover-letters/:documentId`, `.../documents` (workspace). Add nav item "Resume studio" in `CareerLayout` job-seeker nav and Studio header link. Fix Career Studio hard-coded `/jobseeker/career-agent` links to `/career/career-agent` so existing studio navigation actually works.
- **Service client:** `resumeIntelligenceService.js` (same auth/refresh/error conventions as `careerAgentService.js`), multipart helper, blob download helper, abort support.
- **Screens:**
  1. **Resume Studio Home:** cards for Match report, Optimization, CV Builder, Cover letters, Document workspace; recent reports & documents, usage meters, disclaimer.
  2. **Match wizard:** stepper — (a) Resume: drag/drop upload with progress/validation/retry + preview + parsed-content review table with editable fields and low-confidence badges + save corrections, or choose existing/Talent Passport import; (b) Job: tabs TalentSphere opportunity search / paste / upload JD file / external URL with extracted-text review before confirm; (c) Run analysis → navigate report.
  3. **Match Report:** overall ring + band + explicit disclaimer; weight config editor (6 sliders/inputs, reset defaults, exclude keywords, recalc); six category cards with score/weight/points and expandable details; skills/keyword views (matched/partial/missing chips, frequency, JD/resume context snippets, filter tabs); title/experience/education panels; ATS checks list; 5-part recommendation cards; CTA "Optimize for this job" creating session; scan history list.
  4. **Optimization Studio:** header (before/after score, delta, report link, Save optimized version); left section/proposal list filterable; split view original vs proposed per proposal with accept/reject/restore buttons; manual editor for working copy with debounced deterministic `/recalculate`; placeholders highlighted; "Generate more suggestions" action; accepted changes summary; commit creates optimized doc.
  5. **Resume Builder:** document selector/new menu (scratch / import upload / Talent Passport / tailored / duplicate); 5 template cards (Traditional, Modern, Entry-level, Experienced, Technical); editor for header/contact, headline, summary, and all sections (work, education, technical skills, soft skills, projects, certifications, memberships, languages, volunteer, publications, additional) with add/remove/reorder; ATS badge per section + live ATS check; job tailoring target picker; save (autosave/manual), version history/restore, duplicate, rename, delete/restore, export PDF/DOCX.
  6. **Cover Letter Studio:** generation panel (resume source: optimized CV or original / Talent Passport; job source: opportunity/pasted/upload/URL/general; tone; motivation; company notes) + editor with header/recipient/subject/salutation/paragraphs/closing, rewrite toolbar (Rewrite, Shorter, More professional, Persuasive, Focus on fit, Rewrite opening, Personalize), per-paragraph rewrite, preview alternatives, manual edits, version history/restore, export PDF/DOCX.
  7. **Document Workspace:** table/cards with filters (type, status, opportunity, search), metadata (name, type, created/updated, opportunity, version, status), actions view/edit, duplicate, rename modal, download menu, delete (soft) and restore from Trash view.
  8. **AgentWorkspace:** quick prompts updated ("Check my CV for this job", "Optimize my CV for this job", "Generate a cover letter for this job"); renderer for `resume_match_report`, `resume_optimization`, `cover_letter`, `resume_context_required` workspace cards with links to RIE pages; show working-context chips.
- **Styling/accessibility:** reuse `.cs-*` classes + `career.css` base; add `resume-intelligence.css` with RIE components (score ring, category bars, tabs, split diff, builder layout) using brand tokens; semantic buttons/labels, keyboard accessible tabs/drawers, aria-live for progress/score updates, focus states, responsive down to 360 px (single-column stacks), reduced-motion respected.
- **Resilience:** loading/empty/error states with retry; upload error mapping; stale report warnings when document newer than report; toast notifications via sonner.

### 2.10 Testing plan

- Backend `backend/tests/test_resume_intelligence.py` (AI stub patched to raise if called for scoring/recalc; AI-off env):
  - Upload valid PDF (generated via WeasyPrint/reportlab? use pypdf/docx generation or handcrafted minimal PDF), DOCX (python-docx), TXT; corrupt/unsupported/oversized; scanned PDF (image-only, no text) → 422; multi-column PDF formatting diagnostic; missing sections/contact; preview access & ownership.
  - Parsed review & correction PATCH.
  - Job snapshots: opportunity (create Job row), pasted, uploaded JD, URL (mock fetch + SSRF block test), confirm/review, dedupe, edit.
  - Matching: strong fit, weak fit, partial match, missing mandatory, synonyms (`Postgres` ↔ `PostgreSQL`), similar titles (Backend Engineer vs Software Engineer → alias family), unrelated titles, unsupported skills not matched, soft skills, other keywords, education applicable/non-applicable redistribution, experience years/dates, custom weights validation & effect, exclude keyword recalc, keyword frequency/context, ATS checks, 5-part recommendations, disclaimer, no AI calls.
  - Optimization: proposals for summary/experience/skills/missing info (placeholders), accept updates working copy + score improves, reject no change, restore reverts, manual edit + recalc, original document unchanged, commit creates optimized document (new id, original intact), ownership, AI-disabled fallback, no fabricated numeric metrics in deterministic proposals, live recalc does not call AI.
  - CV builder & workspace: create scratch/import/Talent Passport (with profile + work experience)/tailored/duplicate; list; rename; edit/autosave; versions + restore; duplicate; delete + restore; export PDF/DOCX/TXT and parse DOCX text; template key validation; ownership isolation (404 across users); 14 section types accepted.
  - Cover letters: from opportunity, pasted/external snapshot, general, optimized CV, missing company info placeholders, different industries/tone; rewrite actions (shorter, professional, persuasive, opening, paragraph, personalize) deterministic; versions restore; exports; grounding (no invented numbers/employers) and fallback on AI error.
  - Agent: `POST /api/career/agent/conversations/<id>/messages` "Check my CV for this job" with context opportunity → resume_match_report workspace + context persisted; "Optimize my CV for this job"; "Generate a cover letter" uses persisted context/optimized CV → cover_letter workspace; follow-up in a second message reuses context; existing intents unaffected.
  - Entitlements: free usage counters, limit exhaustion → 402, active subscription → unlimited, deterministic recalc/export not counted.
  - Auth: unauthenticated 401, other user 404, non-job-seeker role rejected.
- Regression: run existing `backend/tests/test_career_agent.py` and any other backend tests.
- Frontend: `pnpm lint` (new files) + `pnpm build`; verify route bundle. E2E: if Playwright/browser tooling available in environment, run smoke flow against local dev servers; otherwise document manual/E2E limitation explicitly and cover API-level integration tests.
- Final report: record commands/results, issues found/fixed, limitations, remaining work.

---

## 3. Implementation order

1. Models + migration + registry/ensure helper; `config/resume_intelligence.py`.
2. Core deterministic engine (`text.py`, `taxonomy.py`, `scoring.py`) + unit tests.
3. Parser & service (uploads, parsing, job snapshots incl. URL, reports, usage, AI logging) + tests.
4. Optimization, builder/workspace, cover letter services + tests.
5. Agent integration + tests; blueprint routes + main wiring.
6. Frontend service client, styling, pages, routing/nav, agent workspace cards, Career Studio link fix.
7. Full test runs (backend, frontend lint/build), E2E smoke if feasible, final engineering report.

## 4. Risks & mitigations

| Risk | Mitigation |
|---|---|
| WeasyPrint native libs unavailable in some environments | PDF/DOCX renderer already handles errors; tests assert DOCX + TXT reliably and PDF when available (report limitation). Check WSL environment. |
| AI disabled/misconfigured in tests & deployments | Deterministic fallbacks for every AI workflow; AI strictly optional and schema-validated. |
| Scoring false positives on synonyms | Conservative alias taxonomy + explicit method labels; unsupported skills tested to remain missing. |
| Overwriting user originals | Originals never mutated by optimization; commit creates new document/version; explicit tests. |
| Two parallel systems confusion | RIE is a new, clearly namespaced slice; existing `/api/career-agent/*` and `/api/career/*` APIs remain untouched except agent hook + frontend link fix; document clearly in report. |
| Quota regressions for existing flows | RIE usage ledger is separate; existing Career Studio tests must stay green. |
| SQLite/Postgres JSON/boolean differences | Use Text JSON columns + helper accessors (existing pattern); additive `CREATE TABLE IF NOT EXISTS` migration; avoid DB-specific SQL. |
| Large frontend scope | Reuse existing UI/CSS patterns; focused screens with shared components; build early and often. |
