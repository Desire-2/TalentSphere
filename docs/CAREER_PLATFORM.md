# AI Career Platform

This document records what was actually built, how it is verified, and what
remains limited. It intentionally avoids claims that the code cannot support.

## What this adds

The existing Flask API, authentication, employer/admin roles, payments,
subscriptions, notifications and legacy job/scholarship pages are kept. On top
of them the platform gains a candidate career workspace and a shared
opportunity catalogue.

### One canonical opportunity model

`Job` is now the canonical opportunity record for every non-scholarship type
(24 types, see the matrix below). `Scholarship` stays a separate funded
education record. Both use the `job` / `scholarship` kind in URLs and APIs.

### Opportunity categories

`OPPORTUNITY_TYPES` in `backend/src/models/job.py` is the single source of
truth: 24 job kinds plus `scholarship` = **25 categories**. The taxonomy is
code-managed on purpose so validation, AI prompts and discovery can never drift
apart; admin-managed *content* categories (`JobCategory`, `ScholarshipCategory`)
are separate and live at `/admin/categories`.

`GET /api/opportunities/types` returns every category with its label,
description, **required** fields, **optional** fields and the shared
`field_metadata` (label, input type, options, min/max, storage path, help text).
That single payload drives the composer form, the detail page labels and the
discovery facets — there is no per-category React form.

| Category | Required fields |
| --- | --- |
| `full_time_job` | employment_type, experience_level |
| `part_time_job` | employment_type, experience_level, hours_per_week |
| `remote_job` | timezone, work_mode |
| `contract_job` | employment_type, experience_level, duration_months |
| `temporary_job` | employment_type, experience_level, duration |
| `internship` | duration_months, stipend, study_level |
| `apprenticeship` | duration_months, trade, qualification_awarded |
| `graduate_program` | programme_length_months, start_date, tracks |
| `freelance` | rate_min, rate_max, rate_currency, engagement_type |
| `fellowship` | duration_months, stipend, focus_area |
| `grant` | funding_amount, funding_currency, project_duration_months |
| `training` | provider, duration, cost, certification |
| `research` | research_area, funding_amount, duration_months |
| `mentorship` | duration |
| `exchange_program` | duration |
| `entrepreneurship` | programme_type, funding_available, duration |
| `competition` | prize, team_size, deadline |
| `hackathon` | event_dates, team_size, prize |
| `award` | award_category, eligibility |
| `event` | event_dates |
| `volunteering` | commitment_hours, duration, cause_area |
| `tender` | procuring_entity, deadline |
| `partnership` | partnership_type |
| `other` | opportunity_category |
| `scholarship` | application_deadline |

Every category also carries an optional-field list (employment baseline plus
category extras), so the composer can show a collapsed "Optional details" group
instead of hiding information the reviewer may need.

New fields are additive and created by an idempotent migration:

- `jobs.opportunity_type`, `jobs.details_json`, `jobs.verified_source`,
  `jobs.last_verified_at`
- `scholarships.details_json`
- new tables: matches, candidate preferences, evidence, documents,
  application status events, conversations/messages, agent actions, audit log,
  reports, saved opportunities

Run:

```bash
cd backend
python migrate.py           # apply any pending version (currently 2026_12_15_cv_imports_v2)
python migrate.py --status  # show applied versions
```

The runner records versions in `schema_migrations`, creates missing tables and
columns only, and never drops existing data.

OCR for scanned uploads needs the system `tesseract` binary plus the Python
packages `pytesseract`, `Pillow` and `pypdfium2`. Without them, text-layer PDFs
and DOCX uploads still work; image/scanned-PDF uploads return a clear error
instead of failing silently.

## Candidate workspace

Routes (React Router, `talentsphere-frontend/src/App.jsx`):

| Route | Page |
| --- | --- |
| `/` | Public landing page (live counts/listings from the API) |
| `/discover`, `/discover/:kind/:id` | Public discovery and opportunity detail; matching/saving appear after sign-in |
| `/career` | Career home: brief, matches, deadlines, profile strength |
| `/career/onboarding` | Preferences: target roles, 16 types, countries, remote, compensation, obstacles |
| `/career/agent` | Split view: conversation + grounding workspace |
| `/career/applications`, `/career/applications/:kind/:id` | Application tracker and record detail |
| `/career/saved` | Saved opportunities |
| `/career/documents`, `/career/documents/:id` | Document studio and editor/preview/approval |
| `/career/profile` | Career profile (the facts used by matching and documents) |
| `/career/development` | Skill gaps, training paths, evidence |
| `/career/notifications`, `/career/settings`, `/career/matching` | Updates, preferences/security, published matching rules |

`/career/*` is restricted to authenticated `job_seeker` accounts. Discovery is
public. Legacy `/applications` and `/my-applications` redirect to the career
tracker. `/jobseeker/settings` is still linked from Career settings for privacy,
avatar and account deletion.

The legacy header is preserved (session expiry warnings, role menus, mobile
navigation) and gains Discover plus career workspace/profile/application links.

## Legacy job and scholarship pages

The standalone `/jobs`, `/scholarships` list, detail and apply pages were
removed; Discover is now the only public catalogue.

- `/jobs` → `/discover`
- `/scholarships` → `/discover?types=scholarship`
- `/jobs/:id` → `/discover/job/:id`
- `/jobs/:id/apply` → `/discover/job/:id`
- `/scholarships/:id` → `/discover/scholarship/:id`
- `/scholarships/:id/apply` and `/scholarships/:id/application-success` →
  `/discover/scholarship/:id`
- `/jobs/post` and `/jobs/create` → the employer job composer

Redirects are client-side (`Navigate` with `replace`), so old links and
bookmarks still resolve. Employer, external-admin and internal admin job and
scholarship management screens were left intact.

### Sharing

`ShareOpportunity` (`components/career/ShareOpportunity.jsx`) adds a share
control to every Discover result card and to the opportunity detail header. It
builds a link to the public `/discover/<kind>/<id>` page and offers copy,
WhatsApp, email, LinkedIn, X, Facebook, and the device share sheet when
available. The dialog states that sharing does not submit an application or
imply endorsement. The old `ShareScholarship` dialog is still used by the
external-admin scholarship composer, and `shareJobService` still feeds the
analytics screen; neither is reachable from the public catalogue any more.

## Matching and eligibility

`GET /api/career/matching/criteria` returns the same rules the scorer uses, so
the public "how it works" page cannot drift from the backend.

Relevance is 0–100 from six weighted criteria:

| Criterion | Weight |
| --- | --- |
| Skills overlap | 40 |
| Role and field alignment | 20 |
| Experience alignment | 15 |
| Location and work mode | 10 |
| Compensation fit | 10 |
| Freshness | 5 |

Eligibility is evaluated separately (`eligible`, `needs_confirmation`,
`ineligible`, `unknown`). Mandatory failures (education, experience, location,
deadline, work authorisation) make an opportunity ineligible; it is excluded
from recommendations. A high score never overrides eligibility, and the UI
states that a score is relevance, not a prediction of selection.

## Documents

- Generated only from stored profile facts (`source_facts` are kept).
- Types: CV, cover letter, personal statement and related document types.
- Drafts are editable; editing resets approval.
- Approval is an explicit candidate action.
- Preview, download (PDF when available, printable HTML fallback otherwise).
- Truthfulness check flags claims that cannot be traced to profile fields.
- Nothing is submitted externally by the system, and no external submission is
  reported as confirmed without the candidate recording it.

## Applications

- Internal submissions are real platform records.
- External applications are recorded as self-reported, with an evidence URL and
  an explicit label.
- Status changes create an auditable timeline (`application_status_events`).
- Transitions are validated by the backend; invalid jumps return `422`.
- Withdrawal is a candidate action; employer decisions are company-scoped.

## Agent

- `GET /api/career/agent/capabilities` lists supported intents.
- The agent reads real records through the same services as the UI (profile,
  matches, documents, applications, saved items).
- It proposes state-changing actions; nothing changes until the candidate
  confirms (`confirm`/`dismiss`).
- With no LLM configured or on failure, a deterministic rules-based reply is
  used and labelled as fallback. The UI must not imply an LLM produced it.
- No guarantees of selection, no invented experience, no silent submissions.

## Verification performed

Backend integration tests use the real Flask app and a temporary SQLite database
(no endpoint mocks; only outbound AI and rate limits disabled):

```bash
cd backend
python -m pytest tests -q
# 70 passed
```

Coverage includes discovery/filtering, matching and eligibility, preferences,
saving, document generation/approval/download fallback, internal and external
applications, ownership checks, employer pipeline scoping, invalid transitions,
agent conversation/confirmation, opportunity composer validation, and career
profile persistence.

`tests/test_opportunity_categories.py` is the category matrix. For **all 25**
categories it asserts:

- every field in the schema has presentation metadata with a label, an input
  type and (for selects) options;
- an empty payload reports every required field and nothing else;
- format rules reject bad dates, reversed date ranges, out-of-range numbers,
  unknown select options, bad URLs/emails and non-boolean values;
- publishing is blocked once the deadline has passed, while drafts are not;
- contradictions (e.g. a deadline before the start date) are warnings, not
  errors, so legacy records still save;
- the AI prompt receives only the selected category's fields, and `focus_fields`
  narrows a re-extraction to that section;
- the deterministic fallback stays category-aware and labels itself as fallback;
- scholarships persist column-backed fields **and** free-form details, are
  listed/read/updated through the unified composer endpoints, and respect
  ownership;
- discovery honours the structured filters and the mapped scholarship types;
- admin category CRUD is role-restricted, audited, and hides (never orphans) a
  category that records still reference;
- a status-only update preserves the fields it does not mention, and a status
  change reaches the record kind it names rather than the id collision twin.

Frontend:

```bash
cd talentsphere-frontend
npx eslint <changed paths>   # clean
npm run build                # production build succeeds
```

Known build warning: the main bundle is above Vite's 500 kB advisory threshold.
No code-splitting was introduced in this pass.

### Live browser journey (Flask + Vite + headless Chromium)

A disposable SQLite database was seeded with a candidate, an employer, a
company, one published job and one scholarship. Flask ran on `:5001` with
`CAREER_AGENT_LLM=false`, Vite served the real frontend on `:5173`, and a
headless Chromium session drove the UI over CDP.

The final journey passed 34/34 checks:

- Guest `/career` redirects to `/login`; candidate login lands on `/career`.
- Career home loads its brief and onboarding CTA; the three onboarding steps
  persist and return to the workspace.
- Discovery lists both seeded records; detail renders the explainable score
  breakdown and keeps eligibility separate ("Meets requirements").
- Saving an opportunity persists and appears in the saved list.
- An application draft saves; a tailored CV draft generates from profile facts,
  is approved, previews real profile content, and the internal application
  submits; the timeline and tracker stats then update.
- The agent answers with opportunity context, proposes a document draft, shows
  a Confirm control, and only completes after confirmation.
- Development, notifications, settings, matching rules and career profile pages
  load; a profile edit round-trips through `/api/auth/profile`.
- Public discovery and landing still work for a signed-out visitor.

An earlier full run of the same journey (30 checks, before the agent
confirmation checks were added) recorded zero console errors and zero failed
API responses. In the 34-check run the work environment restarted its dev
servers near the final public-page steps, so the console tail contains
`ERR_CONNECTION_REFUSED` noise for Vite assets; all assertions had passed, and
the agent confirmation flow was also verified cleanly in isolation.

After the legacy pages were removed, a second CDP pass ran 15/15 checks with
zero console errors:

- `/jobs`, `/scholarships`, `/jobs/:id`, `/jobs/:id/apply`, `/scholarships/:id`
  and `/scholarships/:id/apply` all land on the expected Discover URL.
- Discover result cards contain the share control; the share dialog opens,
  shows a `/discover/<kind>/<id>` link, and offers copy plus WhatsApp, email,
  LinkedIn and the other networks.
- The detail header share control opens the same dialog with the detail URL.
- No signed-out header/footer link still points at `/jobs` or `/scholarships`.

The seed and CDP driver lived in a temporary directory and are not committed;
the integration tests above are the reproducible evidence.

### Category-workflow browser pass (live Flask + Vite + Chromium)

Run against the real dev database and the live AI provider (no mocks):

- Discover: the grouped type checklist and the "Refine further" selects render;
  ticking *Tender / procurement* reveals the contextual **Procurement** select,
  choosing *Goods* updates the URL to `?types=tender&procurement_category=goods`
  and adds a removable chip; removing the chip clears it.
- Detail (`/discover/scholarship/1`): the details block renders labelled rows —
  "Study level", "Field of study", "Duration (years)", "Funding coverage",
  "Minimum GPA / grade", "Renewable: Yes" — with no raw snake_case keys.
- Composer: selecting *Tender / procurement* in the source step and extracting a
  real procurement notice produced a **Tender / procurement details** section
  with `procuring_entity` marked required, per-field Accept/Reject, "Accept 1",
  Apply AI, Re-extract and Approve section, plus a collapsed **Optional details**
  group for the remaining tender fields.
- Edit (`/employer/opportunities/edit/2`, a remote job): the form loads, shows
  "Required for Remote job: timezone, work_mode", lists them under "Before
  publishing, complete" and keeps **Publish** disabled until they are filled.
- Admin: `/admin/categories` lists both taxonomies with usage counts and
  edit/delete controls; the review queue's Edit link opens the composer for a
  scholarship with the scholarship-shaped sections ("Confirm this opportunity is
  a scholarship", "Funding & deadline", no skills block) and its saved details.

Zero console errors were recorded during these steps.

### Status-button browser pass

- Employer list: rows now show their real status ("Published") instead of
  defaulting to "Draft", with **Pause / Edit / View / Close** for a published
  record and the scholarship edit link carrying `?kind=scholarship`.
- Pausing that scholarship flipped the row to "Paused" with a **Resume** button
  and no View link; resuming returned it to "Published". The record was left as
  it was found.
- Admin queue: the status filter counts are real ("Published 5") and published
  rows offer Pause + Close.
- The action model itself was exercised over nine status/deadline/completeness
  combinations; each produced the expected primary button, secondary actions and
  blocked reason.

## Employer and admin workspaces

The same `CareerLayout` shell now serves job seekers, employers, internal admins
and external admins, with role-aware navigation and primary actions.

Employer:

- `/employer/dashboard?tab=jobs` lists unified opportunities with draft/publish/
  pause/close actions and an **Edit** link for every record.
- `/employer/opportunities/ai` creates an opportunity from pasted text, a public
  URL or a PDF/DOCX/image upload. Images and scanned PDFs are read with OCR
  (`pytesseract` + `pypdfium2`); text-layer PDFs use the embedded text and fall
  back to OCR only when the layer is unreadable. OCR output is labelled in the
  extraction sources with method, page count and mean confidence, and the review
  screen shows a "scanned document" warning. Extracted fields are suggestions;
  each section must be reviewed and approved before it is applied. Manual edits
  are never silently overwritten. Uploads are capped (10 MB, 10 OCR pages,
  25 MP per image, 20 s per page) and file signatures are checked before OCR.
  Structured AI calls request JSON mode with an 8,192-token budget; reasoning
  preambles, Markdown fences and truncated objects are repaired before use. If
  both AI attempts fail, the response is a labelled rules-based draft that only
  contains facts explicit in the source, with unclear fields left for manual
  entry. The composer renders category fields from the backend field catalog at
  `/api/opportunities/types`: labels, long text, boolean, multi-select, URL,
  email, date, date-range, number (min/max) and select inputs with help text all
  come from that one shared definition — there is no hand-written form per
  category. Required fields carry an asterisk (plus a screen-reader suffix),
  sections collapse, optional category fields sit in a collapsed "Optional
  details" group, and shared fields (employment type, experience level,
  deadline) are resolved by their storage path so `application_deadline` cannot
  render twice.
- Per-field **Accept**/**Reject** applies or discards one suggestion, "Accept N"
  takes every unapproved suggestion in the section, "Apply AI" fills the section
  while preserving manual edits, and **Re-extract** re-reads the source for just
  that section's fields (`focus_fields`). The source step can pre-select a
  category, which is sent as `opportunity_type` and always wins over the AI's
  own guess.
- The review screen surfaces `missing_required_fields`, AI/deterministic
  `warnings`, and `follow_up_questions` — each question has an "Answer" control
  that expands the sections and focuses the matching input.
- `/employer/opportunities/edit/:id` loads an owned opportunity from
  `/api/career/opportunities/mine/:id`, populates the same review form and saves
  through `PUT /api/career/opportunities/:id`. Ownership is enforced server-side.
  Publishing is blocked until the selected category's required fields are filled.

Admin:

- `/admin/opportunities` lists jobs and scholarships in one review queue, with
  status filters, audited publish/pause/close decisions and an **Edit** action
  per row that opens the same composer
  (`/admin/opportunities/edit?id=<ref_id>&kind=<job|scholarship>`). The backend
  records `admin.opportunity_status` events with the actor and a required
  decision note.
- `/admin/categories` manages job and scholarship categories (create, inline
  edit, delete) with usage counts. Deletes that would orphan records hide the
  category instead and say so. Every write is audited
  (`admin.category_create|update|delete`) and job-category writes invalidate the
  category cache. The opportunity *type* taxonomy is code-managed, and the page
  says so.
- `/admin/reports` reviews candidate-submitted opportunity reports.

### Status-aware action buttons

`src/components/career/opportunityStatus.js` is the single definition of what a
status means and which action a record should offer next. Both the employer list
and the admin review queue render from it, so they cannot disagree.

| Status | Primary button | Secondary |
| --- | --- | --- |
| `draft` (complete, deadline ahead) | **Publish** | Edit |
| `draft` (category fields missing) | **Complete details** → composer, with the missing fields named | — |
| `draft`/any (deadline passed) | **Set a new deadline** / **Renew deadline** → composer | Close, while still open |
| `published` | **Pause** | Edit, View, Close |
| `paused` | **Resume** | Edit, Close |
| `closed` | **Reopen** | Edit |
| `expired` | **Set a new deadline** | — |

The wording follows the record (a draft is *published*, a paused one *resumed*,
a closed one *reopened*), and a transition the API would refuse is never offered
as if it were available: publishing past the deadline, or publishing a draft
with empty required fields, routes to the composer with the reason attached.

Three bugs surfaced while building this and are fixed:

- `serialize_job` / `serialize_scholarship` did not return `status`, so **every
  row in both lists rendered as "Draft"** and always showed the draft buttons.
  Both serializers now return `status`, `is_active` and `published_at`.
- The employer status call sent only the id, so a scholarship action was applied
  to the *job* with the same numeric id. It now sends `kind`, and the edit link
  carries it too.
- `PUT /api/career/opportunities/:id` rebuilt its payload from the request body
  alone, so a status-only update blanked the deadline, salary, skills, location
  and application details. It now merges over the stored record
  (`_job_state`), so a partial update changes only what it mentions.

### Discovery filters

`GET /api/opportunities` accepts the shared filters plus thirteen structured
ones — `employment_type`, `experience_level`, `study_level`, `funding_type`,
`work_mode`, `delivery_format`, `event_category`, `event_format`,
`procurement_category`, `partnership_type`, `award_category`, `target_stage`,
`individual_or_team`. They match case-insensitively and also match list or
comma-separated stored values, and they apply to both kinds (a scholarship
carrying `training` is found by `types=training`). Discover shows the four
broad ones always and the rest only when a relevant category is ticked; active
filters appear as removable chips and sync to the URL.

Detail pages render every `details` entry as a labelled fact row — category
order first, then the rest — with booleans as Yes/No, readable dates, grouped
numbers and currency folded into its amount. Labels come from the same field
catalog the composer uses.

Both workspaces share the atlas-inspired visual language (display typography,
teal/navy chips, warm paper background) and collapse cleanly at mobile widths.
The sidebar uses one unified "Opportunities" entry for the admin review queue
instead of separate "Jobs" and "Scholarships" links; the legacy management
screens remain reachable from action links on the Opportunities page. External
admins get their own workspace-specific sidebar (their jobs, scholarships,
analytics and templates) rather than the internal admin menu.

## Honest limitations

- Visual QA was done by inspecting DOM/rendered text and screenshots where
  possible; fine-grained visual parity was not machine-verified.
- The migration runner has been exercised on SQLite. It has not been executed
  against the production PostgreSQL database in this environment.
- PDF generation depends on the runtime (WeasyPrint and fonts). The printable
  HTML fallback is part of the design, not a hidden failure.
- AI generation/agent replies depend on configured providers. The deterministic
  fallback is intentionally labelled and was tested with the AI call mocked.
  Structured extraction now requests JSON mode with an 8,192-token budget and
  parses prose/fences/`<think>` blocks and truncated objects defensively; if all
  attempts fail, a rules-based draft is returned with `extraction.method:
  fallback` and a UI warning instead of a hard error. That fallback only copies
  explicit facts from the source and never invents dates, pay or URLs.
  In browser QA the OCR step (94% confidence) and the subsequent live AI
  extraction both succeeded end-to-end; no draft was invented.
- Legacy public pages (jobs, scholarships, companies) still use their original
  header/footer styling; the new career shell is applied to landing, discovery
  and the candidate workspace.
- The employer unified opportunity panel covers creation, editing and lifecycle
  actions. Deeper employer pipeline views (per-stage candidate boards) still use
  the legacy management screens.
- The notifications page pages through results with Older/Newer controls instead
  of infinite scroll; unread-only and type filters are not surfaced in the UI.
- Backend integration tests run on SQLite with local dev servers. The category
  browser pass additionally ran against the local PostgreSQL dev database and
  the live LLM provider, but not on a deployed environment. Redis and blob
  storage were not exercised (Redis is unavailable here, so the app falls back
  to in-memory caching).
- No new database columns were added by the category work, so `migrate.py`
  needed no new version; the schema changes above are from earlier passes.
- `npx eslint src` still reports pre-existing problems in legacy files
  (shareScholarshipService, uploadService, constants, dashboardUtils and others).
  Every file touched by this work is clean; the legacy debt was left alone.
- `study_level` is intentionally free text with a known-value list rather than a
  closed select, because several categories accept more than one level
  ("graduate, phd"). Values outside the list produce a warning, not an error, so
  legacy records keep saving.
- The composer's optional-field group is collapsed by default; a reviewer must
  open it to see optional category fields.
- The browser journey covered the internal application path. The external
  "apply on provider site" record flow is covered by integration tests, not by
  a live browser replay.
- Legacy footer links unrelated to this work (for example pricing, press,
  salary guide) remain as they were and may route to the 404 redirect.
