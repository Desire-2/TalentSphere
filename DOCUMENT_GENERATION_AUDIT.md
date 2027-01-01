# Technical Audit Report: CV & Cover Letter Generation Engine

**Date:** 2025  
**Auditor:** Principal AI Engineer  
**Scope:** Complete document generation pipeline in AfriTech Bridge TalentSphere

---

## Executive Summary

The TalentSphere platform contains **two parallel CV generation pipelines** with significant overlap but different architectural philosophies:

1. **Legacy CV Builder** (`backend/src/services/cv/`) — Refactored from 2,667 lines to modular components
2. **Resume Intelligence Engine** (`backend/src/services/resume_intelligence/`) — Newer, deterministic scoring + document workspace

Both pipelines feed into the **Career Agent** (`backend/src/services/career_agent/`) for AI-powered content generation, and share the **CareerDocumentRenderer** for PDF/DOCX export.

**Overall Assessment:** The system has solid foundations (modular architecture, banned phrase lists, evidence-based writing, deterministic scoring, versioning) but suffers from **generic output, weak design intelligence, no human approval workflow, and no quality assurance**.

---

## Phase 1: Current Pipeline Analysis

### 1.1 Information Collection

| Source | Method | Quality |
|--------|--------|---------|
| Talent Passport | `importTalentPassport()` API | Good - structured profile data |
| Existing CVs | Upload → `ResumeIntelligenceParser` (heading/pattern-based) | Good - deterministic, reports confidence |
| Employment History | `job_seeker_profile` + `work_experiences` | Manual entry, inconsistent |
| Education | `educations` table | Basic fields only |
| Skills | Profile `skills`, `technical_skills`, `soft_skills` | Free text, no taxonomy enforcement |
| Projects/Portfolio | `projects` table | Minimal fields |
| Certifications | `certifications` table | Basic |

**Gap:** No unified **Candidate Evidence Profile** that classifies information as verified/inferred/missing/unverified.

### 1.2 Talent Passport Retrieval

- `resumeIntelligenceService.importTalentPassport()` → Creates document from profile
- Uses `job_seeker_profile` + `work_experiences` + `educations` + `certifications`
- No intelligent synthesis — direct field mapping

### 1.3 CV Parsing

**`ResumeIntelligenceParser`** (deterministic, no AI):
- Heading detection via `_HEADING_TYPES` aliases (75+ patterns)
- Section normalization with type mapping
- Confidence scoring + fields needing review
- Extracts: header, sections (entries with heading/subheading/dates/location/text/bullets)
- 10MB limit, PDF/DOCX/TXT via `CareerExtractionService` (OCR for scans)

**Strengths:** Deterministic, explainable, no hallucination  
**Weaknesses:** Heading-dependent, struggles with non-standard layouts

### 1.4 AI Content Generation

**Legacy CV Builder** (`CVPromptBuilder`):
- Single-shot full CV or section-by-section
- **Banned phrases** (Tier 1 hard: 35 phrases, Tier 2 soft: 10 phrases)
- **Preferred verbs** palette (50 concrete verbs)
- Humanization second pass (rewrites AI-sounding phrasing)
- Job matching via `CVJobMatcher` (relevance score, skill gaps, keyword density)
- ATS scoring via `CVBuilderEnhancements`

**Career Agent** (`CVContentAgent` + `CVStrategyAgent`):
- Strategy phase: professional identity, section strategy, template selection
- Content phase: evidence-backed generation with `evidence_ids`
- Humanization agent: bounded rewrites with citation preservation
- Inline writing assistant: targeted improvements
- Factual consistency service: deterministic citation + numerical claim verification

**Root Cause of Generic Output:**
1. Banned phrases applied reactively (post-generation cleanup)
2. Humanization pass optional and can fail silently
3. No **candidate evidence profile** — AI doesn't know what's verified vs inferred
4. No **pre-generation questioning** for missing critical information
4. Section-by-section loses holistic narrative coherence
5. Professional summary still allows generic openings despite prompt guidance
6. Same prompt structure for all professions (no role-specific strategies)

### 1.5 Relevance Determination

- `CVJobMatcher.analyze_match()` → relevance score (0-100), matching skills, skill gaps, transferable skills, experience match
- `tailoring_strategy` dictates focus: `bridge_skills`, `highlight_transferable`, `emphasize_experience`
- Keyword density analysis from job posting
- Experience relevance scoring per role (0-100)

**Gap:** No deep job requirement analysis (responsibilities, success criteria, team context, tech stack priority)

### 1.6 Professional Summary Generation

Prompt guidance exists (3-5 sentences, specific positioning, unique signal, 1-2 outcomes, no company names) but:
- AI still produces "Results-driven professional with X years..." patterns
- Humanization pass catches some but not all
- No verification that summary claims are evidenced
- No profession-specific summary templates

### 1.7 Experience Description Generation

Prompt rules: vary openings, vary lengths, metrics only where data supports, at least 1 tool/tech bullet + 1 collaboration bullet per role.

**Weaknesses:**
- Depth by relevance score (70%+ = 5-6 bullets, <30% = 2-3 bullets) — good
- But no distinction between responsibilities/achievements/projects
- No profession-specific bullet patterns
- No verification that metrics are supported by evidence

### 1.8 Skills Selection & Organization

Prompt: categorize (Languages, Frameworks, Cloud, Analytics, Design Tools), job-relevant first, exact format from job posting, 12-20 technical skills.

**Gap:** No evidence linkage — skills listed without citing which role/project demonstrates them

### 1.9 Template Selection

**Legacy Builder** (5 styles): professional, creative, modern, minimal, executive  
**Resume Intelligence** (5 builder templates → 10 Career Agent templates):
| Builder Key | Registry Template | Description |
|-------------|-------------------|-------------|
| traditional | ats_safe | Conservative, grayscale |
| modern | modern_professional | Clean with accent |
| entry-level | graduate | Education-forward |
| experienced | executive | Leadership-forward |
| technical | technical | Skills-forward |

**Gap:** Only 5 templates exposed to builder; templates are CSS variations, not distinct design philosophies

### 1.10 Document Layout Rendering

**CareerDocumentRenderer** (`export.py`):
- PDF: WeasyPrint (HTML → PDF)
- DOCX: python-docx (basic styling)
- TXT: Plain text
- Template CSS injected into HTML for PDF
- DOCX uses hardcoded styles (no template awareness)

**Issues:**
- Single font stack (Arial/Helvetica) for all templates
- Fixed margins (12-14mm), no dynamic adjustment
- No pagination engine — relies on WeasyPrint auto-layout
- No widow/orphan prevention
- No section grouping / heading-with-content protection
- DOCX completely ignores template design (no accent colors, no typography variation)
- No visual quality assurance

### 1.11 PDF Generation

WeasyPrint with:
- `@page` margins: 12mm top, 14mm bottom/sides
- Page counter in footer
- Template CSS scoped under `.tpl-{key}`
- Base CSS + design CSS

**Issues:** No font embedding control, no page break hints, no overflow detection

### 1.12 DOCX Generation

python-docx with:
- Hardcoded margins (0.55" top/bottom, 0.65" left/right)
- Aptos font, 10pt
- Basic heading/bullet styling
- **Zero template awareness** — same output regardless of template

### 1.13 Page Breaks & Spacing

- CSS `break-inside: avoid` on sections/entries
- Fixed margins
- No dynamic spacing scale
- No content overflow detection
- No orphaned heading prevention beyond `break-inside: avoid`

### 1.14 Document Preview

Frontend: `CvBuilderPage.jsx` — section-based form editing, no visual preview of rendered document
- Template selector shows name only
- No zoom, no page navigation
- No accurate representation of PDF/DOCX output

### 1.15 User Approval/Rejection

- Documents saved directly (`createDocument`, `updateDocumentContent`)
- Versioning exists (`save_version`) but not exposed as review workflow
- No diff view, no change explanations, no per-suggestion accept/reject
- Cover letters: `rewriteCoverLetter` with `apply: true` — immediate overwrite

---

## Root Causes of Generic Output

| Category | Root Cause |
|----------|------------|
| **Content** | No candidate evidence profile (verified/inferred/missing classification) |
| **Content** | No pre-generation intelligent questioning |
| **Content** | Banned phrases reactive, not proactive |
| **Content** | Humanization pass optional, can fail silently |
| **Content** | Section-by-section loses narrative coherence |
| **Content** | No profession-specific writing strategies |
| **Content** | Skills listed without evidence linkage |
| **Content** | No verification of metrics/claims against evidence |
| **Design** | Templates = CSS variations, not design philosophies |
| **Design** | Single font stack across all templates |
| **Design** | DOCX rendering ignores template design |
| **Design** | No pagination engine / page break intelligence |
| **Design** | No visual quality assurance |
| **Workflow** | No human approval workflow |
| **Workflow** | No diff/comparison view |
| **Workflow** | No change explanations |
| **Workflow** | No inline writing assistant in builder UI |

---

## Phase 2-12: Implementation Plan

### Phase 2: Career Agent Intelligence

**2.1 Candidate Evidence Profile**
- New service: `CandidateEvidenceProfileBuilder`
- Classify all data: `verified` (explicit), `inferred` (reasonable interpretation), `missing` (would improve CV), `unverified` (needs confirmation)
- Evidence IDs linked to every claim
- API: `build_evidence_profile(user_id, job_id?)`

**2.2 Job Requirement Analysis**
- Extend `JobAnalysisService` to extract:
  - Responsibilities (parsed from description)
  - Success criteria / KPIs
  - Team context (size, structure)
  - Tech stack priority (must-have vs nice-to-have)
  - Culture signals
  - Seniority expectations beyond years

**2.3 Intelligent Pre-Generation Questions**
- New `ClarificationQuestionGenerator`:
  - Analyze evidence profile + job requirements
  - Identify high-impact missing information
  - Generate targeted questions (max 5 per session)
  - Allow skip with "generate with verified info only"
  - Never invent answers

### Phase 3: CV Content Strategy Engine

**3.1 Professional Positioning**
- `ContentStrategyEngine.analyze()` → returns:
  - Professional identity (1-sentence)
  - Target role alignment
  - Narrative angle
  - Section priority order
  - Information to exclude/shorten

**3.2 Profession-Specific Strategies**
- Strategy registry by profession family:
  - Software Engineer → technical depth, project complexity, scale
  - Project Manager → delivery, stakeholder management, methodology
  - Accountant → compliance, accuracy, systems, audit
  - Data Analyst → tools, insights, business impact
  - Sales → revenue, pipeline, relationships, quota attainment
  - Marketing → campaigns, channels, metrics, brand
  - HR → talent acquisition, employee relations, policy
  - Operations → process improvement, cost reduction, scale

**3.3 Summary Generation**
- Template-based by profession + seniority
- Evidence-linked claims only
- 3-5 sentences, specific positioning, unique signal
- No company names, no generic openings

**3.4 Experience Writing**
- Responsibility vs Achievement vs Project classification
- Profession-specific bullet patterns
- Strong action verbs from preferred palette
- Metrics only where evidenced
- Vary openings, vary lengths enforced programmatically

### Phase 4: Professional Document Design Intelligence

**4.1 Template Design System**
Create 7 distinct design families (not CSS variations):

| Family | Typography | Layout Philosophy | Best For |
|--------|------------|-------------------|----------|
| Executive Professional | Serif (Georgia/Cambria) + Sans | Strong hierarchy, double rules, small caps | Senior, Management |
| Modern Corporate | Sans (Inter/Helvetica) | Clean, subtle accents, clear separation | Corporate, Business |
| Technical Professional | Mono accents (JetBrains Mono) | Skills-forward, left-bar headings | Engineering, IT, Data |
| Academic Research | Serif (Cambria) | Publications-first, italic roles | Research, Academic |
| Graduate Entry-Level | Sans friendly | Education/projects emphasized | Early career |
| Creative Professional | Distinctive sans + controlled color | Visual hierarchy, personality | Creative roles |
| Minimalist ATS | Single-column, standard headings | Maximum parse safety | Conservative ATS |

**4.2 Design Rules Engine**
- Typography: Professional font pairs, consistent scale, embedding for PDF
- Spacing: 8px base unit, predictable scale, consistent margins
- Hierarchy: Name > Headline > Sections > Entries > Bullets
- Color: Navy (#0B1C3A) primary, Teal (#3ECFB2) / Orange (#F07C2E) restrained accents
- Layout: Single-column, aligned dates, no content collisions

**4.3 Pagination Engine**
- Dynamic page composition (not WeasyPrint auto)
- Heading-with-content protection
- Widow/orphan prevention
- Section grouping (keep related entries together)
- Content overflow detection → auto-adjust spacing / suggest 2 pages
- Header/footer management

### Phase 5: Document Rendering & Quality Control

**5.1 Rendering Improvements**
- PDF: WeasyPrint with font embedding, page break hints (`page-break-before/after/inside`)
- DOCX: Template-aware styling (font, color, spacing per design family)
- Font subsets embedded in PDF
- Consistent output across formats

**5.2 Visual Quality Assurance**
- Post-render inspection (PDF → images via pdf2image or similar):
  - Overflow detection
  - Overlapping text
  - Inconsistent margins
  - Unexpected blank pages
  - Poor spacing
  - Font substitution
  - Awkward page breaks
- Regenerate on serious defects (max 2 retries)

**5.3 Content Quality Assurance**
- Unsupported statement detection
- Fabricated metric detection (numbers not in evidence)
- Repeated phrase detection
- Generic summary detection
- Irrelevant skill detection
- Date consistency check
- Spelling/grammar (language_tool_python)
- Job relevance scoring

### Phase 6: Human Approval Workflow

**6.1 Workflow States**
```
DRAFT → STRATEGY_REVIEW → QUESTIONS → GENERATION → PREVIEW → EXPLAIN → APPROVE → EXPORT
```

**6.2 Review Interface**
- Full document preview (accurate to export)
- Side-by-side: Original vs Improved
- Per-section accept/reject
- Change explanations (what/why)
- Template switcher (preserves content)
- Download only after explicit approval

**6.3 Version Control Integration**
- Every generation = new version
- Restore previous versions
- Diff viewer between versions

### Phase 7: Career Agent Proactivity

**7.1 Scenario Intelligence**
- CV Upload → Analyze weaknesses → Explain → Recommend improvements
- Job Selection → Relevance analysis → Highlight relevant experiences
- CV Request → Positioning → Questions → Template → Generate
- Cover Letter → Reuse approved CV + job context
- Limited Experience → Education/Projects/Transferable skills emphasis
- Extensive Experience → Career progression/Leadership/Achievements
- Generic CV → Strong general-purpose without imaginary job

**7.2 Context Retention**
- Working memory: candidate profile, original CV, approved CV, target job, match analysis, approved changes, selected design, generated cover letter

### Phase 8: Document Design Preview

**8.1 Workspace UI**
- Accurate preview (same rendering engine)
- Template gallery with live preview
- Typography/color swatches
- Page navigation, zoom
- Inline editing with AI suggestions sidebar
- Quality indicators (ATS, visual, content)
- Export options (PDF/DOCX/TXT)

### Phase 9: Cover Letter Design

- Professional letter format (not CV layout)
- Consistent typography with CV template family
- Proper margins, spacing, headers
- Personalized, concise, complementary to CV

### Phase 10: Evaluation Tests

Test matrix across 10 personas × content/design/factual integrity criteria.

### Phase 11: Engineering Implementation

Modular services:
1. `CandidateEvidenceProfileBuilder`
2. `JobRequirementAnalyzer`
3. `ClarificationQuestionGenerator`
4. `ContentStrategyEngine`
5. `CVWriter` (profession-specific)
6. `CoverLetterWriter`
7. `TemplateSelector`
8. `DocumentRenderer` (PDF/DOCX with design awareness)
9. `VisualQualityInspector`
10. `FactualVerifier`
11. `ApprovalWorkflowManager`

### Phase 12: Acceptance Criteria

All 12 criteria demonstrated with test evidence.

---

## Priority Implementation Order

| Priority | Component | Effort | Impact |
|----------|-----------|--------|--------|
| 1 | Candidate Evidence Profile | Medium | Foundation for all intelligence |
| 2 | Profession-Specific Content Strategies | High | Eliminates generic output |
| 3 | Template Design System (7 families) | High | Professional visual quality |
| 4 | Pagination Engine | Medium | Layout correctness |
| 5 | DOCX Template-Aware Rendering | Medium | Format parity |
| 6 | Visual Quality Inspector | Medium | Reliability |
| 7 | Human Approval Workflow | High | User control |
| 8 | Pre-Generation Questioning | Medium | Factual integrity |
| 9 | Inline Writing Assistant Integration | Medium | Edit quality |
| 10 | Cover Letter Design Parity | Low | Completeness |

---

## Files to Modify/Create

### New Services
- `backend/src/services/candidate_evidence.py`
- `backend/src/services/job_requirements.py`
- `backend/src/services/content_strategy.py`
- `backend/src/services/cv_writer.py`
- `backend/src/services/cover_letter_writer.py`
- `backend/src/services/visual_quality.py`
- `backend/src/services/approval_workflow.py`

### Enhanced Services
- `backend/src/services/cv/prompt_builder.py` — profession-specific strategies
- `backend/src/services/cv_builder_enhancements.py` — integrate evidence profile
- `backend/src/services/career_agent/document_generation.py` — use new writers
- `backend/src/services/career_agent/export.py` — template-aware DOCX, pagination hints
- `backend/src/services/career_agent/templates.py` — 7 design families
- `backend/src/services/resume_intelligence/documents.py` — approval workflow

### Frontend
- `talentsphere-frontend/src/pages/career/resume-intelligence/CvBuilderPage.jsx` — preview, workflow
- `talentsphere-frontend/src/pages/career/resume-intelligence/CoverLetterPage.jsx` — workflow
- New: `DocumentPreview.jsx`, `TemplateGallery.jsx`, `ApprovalDialog.jsx`

### Tests
- `backend/tests/test_document_generation.py` — comprehensive test matrix

---

## Risk Mitigation

| Risk | Mitigation |
|------|------------|
| Breaking existing documents | Version all changes, backward compatibility for content shape |
| AI cost increase | Bounded token budgets, caching, deterministic fallbacks |
| Rendering regression | Visual regression tests on every render |
| Performance | Async generation, progress streaming, section-by-section option |
| Template migration | Map old template keys to new design families |

---

*End of Audit Report*