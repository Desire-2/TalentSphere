# Phase 1 — Public Jobscan Resume/ATS Workflow Research

**Research date:** 2026-12-31
**Investigator:** TalentSphere engineering
**Scope:** Publicly observable Jobscan resume-matching, ATS-checking, optimization, CV-building, cover-letter, LinkedIn-optimization and job-tracking workflows, used as a **product-behaviour benchmark only**. No Jobscan branding, copy, code, prompts, proprietary algorithms or visual design were copied.

## 0. Method & evidence classification

Research used only public, unauthenticated pages fetched over HTTP from `https://www.jobscan.co` (homepage, sitemap, product pages, tutorial/FAQ pages). No account was created and no authenticated interaction with `app.jobscan.co` was performed.

Every feature below carries one of these labels:

| Label | Meaning |
|---|---|
| **Fully observed** | The behaviour was directly visible on a public page (marketing copy, embedded product demo screenshot, tutorial steps, FAQ answer, embedded sample UI). |
| **Partially observed** | Only marketing description or a static sample/demo view was visible; details of the real interaction are inferred from copy and labelled as such. |
| **Publicly documented but not interactively verified** | The vendor documentation/tutorial/FAQ describes the behaviour, but no live authenticated run was performed. |
| **Not accessible for verification** | Login-gated, paywalled, or backend-only behaviour; only the vendor's claim or the existence of a plan tier is known. |

**Sources consulted**

- `https://www.jobscan.co/` (homepage, product tabs, pricing/premium FAQ)
- `https://www.jobscan.co/sitemap.xml`
- `https://www.jobscan.co/resume-scanner`
- `https://www.jobscan.co/ai-optimize`
- `https://www.jobscan.co/cover-letter-generator`
- `https://www.jobscan.co/resume-builder`
- `https://www.jobscan.co/jobscan-tutorial`
- `https://www.jobscan.co/linkedin-optimization`
- `https://www.jobscan.co/ai-resume`
- `https://www.jobscan.co/resume-summary-generator`

---

## 1. Feature inventory

### 1.1 Platform-level features (homepage)

| # | Feature | What is publicly observable | Classification | Notes / evidence |
|---|---|---|---|---|
| P1 | Match Report | Landing-page tab describing a match report for a resume against a specific job. | Partially observed | Marketing page only; detailed view is inside scan page/demo. |
| P2 | AI Optimize | Tab presenting an AI rewrite workspace. | Partially observed | Detailed on `/ai-optimize`. |
| P3 | Job Match | Tab presenting job-fit features. | Partially observed | No standalone public sub-page captured. |
| P4 | LinkedIn Optimization | Profile URL + job descriptions → optimized LinkedIn sections. | Publicly documented but not interactively verified | Dedicated page + tutorial. |
| P5 | Auto Apply | Tab describing automated application help; credits vary by plan. | Publicly documented but not interactively verified | No interaction; credits are marketing/pricing claims. |
| P6 | Resume Builder | Tab describing the builder; free tier advertised. | Partially observed | Dedicated page + demo screenshots. |
| P7 | Job Tracker | Tab describing application tracking. | Publicly documented but not interactively verified | Tutorial describes five-column tracker. |
| P8 | Cover Letter Generator | Tab + dedicated page. | Partially observed | Detailed page; download is PDF only per page copy. |
| P9 | ATS Detection | Company-name / URL input on homepage to infer which ATS an employer uses; recommended 75% match threshold; "3× more interview callbacks" marketing claim. | Partially observed | The claim is vendor marketing, not a verified outcome. |
| P10 | Free vs Premium plans | Free: limited monthly scans (marketing states 5 scans/month), resume builder, Job Tracker, summary generator. Premium (7-day trial advertised): unlimited scans, AI Optimize, cover letter generator, LinkedIn Optimizer, AI Job Match, Auto Apply credits, Interview Practice. | Publicly documented but not interactively verified | Exact limits/credits vary by page and date; treated as entitlement product shape, not copied into TalentSphere pricing. |

### 1.2 Resume Scanner / Match Report

| # | Feature | What is publicly observable | Classification |
|---|---|---|---|
| S1 | Resume input | Upload a PDF or DOCX, or paste resume text. | Fully observed (page instructions) |
| S2 | Job-description input | Paste the job description; upload or URL flow not shown on this page. | Fully observed (paste); other inputs Not accessible for verification |
| S3 | Match Rate | Overall `/100` score with five scored categories and per-category issue counts. | Fully observed (marketing + demo UI) |
| S4 | Scored categories | ATS Readability/Searchability, Keywords & Skills, Content Strength, Job Match, Formatting. | Fully observed (page text/demo) |
| S5 | 30+ checks | Marketing states 30+ checks across the categories. | Partially observed (exact list not fully published) |
| S6 | Priority order of match-rate factors | Tutorial FAQ states priority order: Hard skills → Education level (only when an advanced degree is requested) → Job title → Soft skills → Other keywords. | Publicly documented but not interactively verified |
| S7 | Factors excluded from match rate | Word count and measurable-results count are presented as tips, **not** part of the match rate. | Publicly documented but not interactively verified |
| S8 | Searchability checks | ATS readability/searchability section; specific public checks: contact info (physical address, email), summary presence, exact job title, hard skills, soft skills, job-specific terms. | Fully observed (list on page) |
| S9 | Keyword usage / repetition | Report shows job-specific terms and notes frequency (sample: "SQL appears in JD 3 times, missing"). | Fully observed (demo/sample) |
| S10 | Keyword context view | "Highlighted Skills" shows keywords in context across resume and JD. | Publicly documented but not interactively verified |
| S11 | Exclude-skill control | A "Report" link on a skill excludes it from scoring and recalculates the match rate. | Publicly documented but not interactively verified |
| S12 | Predicted skills | ML-inferred adjacent skills, explicitly **not** affecting score. | Publicly documented but not interactively verified |
| S13 | Recruiter tips | Measurable results count, filler/negative keyword phrases ("responsible for", "team player"), recommended word count (~640 words sample). | Fully observed (page + tutorial) |
| S14 | Spelling & grammar | Included in content checks. | Publicly documented but not interactively verified |
| S15 | Formatting checks | File type, single column, text-in-table risk, contact details in header/footer; when a file is uploaded also font/size, colour, margins, alignment, images. | Publicly documented but not interactively verified (checks named publicly) |
| S16 | ATS-specific tips | Guidance tailored for Workday, Greenhouse, Lever, Taleo, iCIMS, Ashby, Oracle HCM, BambooHR. | Fully observed (page copy) |
| S17 | Scan history | Saved scans with application status tracking. | Publicly documented but not interactively verified |
| S18 | Explicit disclaimer | Page states the match rate is a visualisation tool, **not** the employer's ATS score. | Fully observed |
| S19 | Rescan after optimization | Four-step flow: upload/paste resume → paste JD → improve with AI Optimize (accept/reject) → rescan. | Fully observed (page instructions) |

### 1.3 AI Optimize workspace

| # | Feature | What is publicly observable | Classification |
|---|---|---|---|
| O1 | Two-panel workspace | Left: match score + skills list with Searchability / Skills / Recruiter Tips tabs. Right: plain-text resume. | Fully observed (demo) / Publicly documented (interaction) |
| O2 | Missing-skill navigation | Clicking a missing skill jumps to the relevant resume section and shows an inline suggestion. | Publicly documented but not interactively verified |
| O3 | Accept / reject suggestion | One-click accept or reject per suggestion; rejected suggestions are not applied. | Publicly documented but not interactively verified |
| O4 | Compare mode | Side-by-side original vs optimized resume with before/after scores. | Fully observed (page/demo) |
| O5 | Edit mode | Free typing in the optimized resume. | Publicly documented but not interactively verified |
| O6 | Phrase suggestions | Up to 3 bullet alternatives for a skill/target. | Publicly documented but not interactively verified |
| O7 | Change tracking | Accepted/rejected decisions tracked per suggestion; optimized copy separate from original. | Partially observed (demo shows accept/reject) |
| O8 | Download | Download optimized resume "as-is", preserving original formatting. | Publicly documented but not interactively verified |
| O9 | Cover-letter tab | "Generate Cover Letter" inside the same workspace using the resume text; page recommends optimizing first. | Publicly documented but not interactively verified |
| O10 | Track button | Adds the job/scan to Job Tracker. | Publicly documented but not interactively verified |
| O11 | Underlying model | Tutorial mentions GPT-4 (vendor implementation detail; **not copied**). | Publicly documented but not interactively verified |

### 1.4 Cover Letter Generator

| # | Feature | What is publicly observable | Classification |
|---|---|---|---|
| C1 | Inputs | Upload a resume or pick a saved resume; paste the job description (page advises leaving out benefits/legal text). | Fully observed (page copy) |
| C2 | Generate button | One-click generation from resume + JD. | Fully observed (page copy) |
| C3 | Rewrite options | "Make it shorter", "More professional", "Focus on achievements", "Focus on skills match". | Fully observed (page copy) |
| C4 | Edit lines | Generated lines are editable. | Fully observed (page copy) |
| C5 | Download | PDF download (page does not advertise Word). | Fully observed (page copy) |
| C6 | Save to tracker | Letter saved to the job card in Job Tracker. | Fully observed (page copy) |
| C7 | Structure guidance | Header, date + recipient, greeting, opening, relevant experience, fit, closing. | Fully observed (page copy) |
| C8 | Formatting guidance | 250–400 words, one page, 1-inch margins, 10.5–12 pt single typeface, single column, no tables/graphics. | Fully observed (page copy) |
| C9 | Templates | 8 styles named: Classic, Brief, Simple, Professional, Modern, Basic, Creative, Career Change. | Fully observed (page copy) |
| C10 | ATS keywords & premium | FAQ states letters include ATS-friendly keywords and the feature is premium/trial. | Publicly documented but not interactively verified |
| C11 | Interactive editing experience | Live editor, paragraph-level controls, persistence. | Not accessible for verification |

### 1.5 Resume Builder

| # | Feature | What is publicly observable | Classification |
|---|---|---|---|
| B1 | Start methods | Start fresh; upload & convert to ATS-friendly format; import from LinkedIn. | Fully observed (page copy) / Publicly documented (interaction) |
| B2 | Templates | Classic, Modern, Simple, Professional, Minimal, Compact, Executive, Student, Functional (9 named). | Fully observed (page copy) |
| B3 | Editor sections | Profile Info, Summary, Work Experience (sample 2 positions / 3 bullets), Education, Core Skills (auto-added), plus Certificates, Volunteering, Projects, Languages, etc. via add-section control. | Fully observed (page + tutorial) |
| B4 | Work experience fields | Job title, employer, location, company URL, start/end dates, summary, bullet highlights. | Fully observed (tutorial) |
| B5 | Education fields | Institution, degree type, area of study, dates, GPA, institution URL. | Fully observed (tutorial) |
| B6 | Basic info fields | Name, title/headline, email, phone, website, LinkedIn, other URLs, address. | Fully observed (tutorial) |
| B7 | Live ATS badge / tooltip | Per-section ATS indicator with tooltip; warning if a renamed section is not a standard heading. | Fully observed (demo) |
| B8 | Section management | Reorder, rename, add sections. | Fully observed (demo/tutorial) |
| B9 | Skills assistant | "Guide me" tips, AI-suggested skills for a target title, one-click add. | Fully observed (demo) |
| B10 | AI Resume Coach | One-question-at-a-time interview producing Accept/Revise proposals; premium chat coach. | Partially observed (demo) / Publicly documented (premium) |
| B11 | AI summary generator | Available after work experience is added. | Fully observed (demo) |
| B12 | AI bullet suggestions | Suggested bullets, optionally focused on up to 2 selected core skills. | Fully observed (demo) |
| B13 | Resume manager | Unlimited base resumes; duplicate and tailor to a job. | Publicly documented but not interactively verified |
| B14 | Export | Free PDF + DOCX download; download modal asks for a resume name and saves it as a base resume. | Fully observed (page/tutorial) |
| B15 | Job matching to resume | Jobs matched against the resume; labels shown: TOP MATCH / GOOD MATCH. | Fully observed (demo) |
| B16 | Sample scan results | Demo shows 46% → 82% with fix counts per category. | Fully observed (marketing demo) |
| B17 | Embedded interview practice | Mock UI with question, recording timer, pace (words/min), filler words, negative tone counts. | Partially observed (demo UI only; no public functional spec) |

### 1.6 Job Tracker

| # | Feature | What is publicly observable | Classification |
|---|---|---|---|
| T1 | Pipeline columns | Saved / Applied / Interview / Offer / Rejected (five columns). | Publicly documented but not interactively verified |
| T2 | Manual add job | Description, title, company, listing URL, salary. | Publicly documented but not interactively verified |
| T3 | Attachments | Resume and cover letter attached per job card. | Publicly documented but not interactively verified |
| T4 | Interview details | Details + email reminder. | Publicly documented but not interactively verified |
| T5 | Notes tab | Free-form notes per job. | Publicly documented but not interactively verified |
| T6 | Archive | Archive/remove a tracked job. | Publicly documented but not interactively verified |
| T7 | Thank-you note | Generator with 2 templates (short; detailed with personal reference). | Publicly documented but not interactively verified |
| T8 | Browser extension | Scan / Save buttons on job pages. | Publicly documented but not interactively verified |
| T9 | Job search | Filters: date, type, distance. | Publicly documented but not interactively verified |

### 1.7 LinkedIn Optimizer

| # | Feature | What is publicly observable | Classification |
|---|---|---|---|
| L1 | Inputs | LinkedIn profile URL + 3 or more job descriptions. | Publicly documented but not interactively verified |
| L2 | Section score checks | Profile section scoring checks. | Publicly documented but not interactively verified |
| L3 | Missing keywords | Missing keywords with frequency + placement guidance. | Publicly documented but not interactively verified |
| L4 | AI headline | Generated headline, maximum 220 characters. | Publicly documented but not interactively verified |
| L5 | AI About/summary | Generated summary of roughly 250–300 words. | Publicly documented but not interactively verified |

### 1.8 Other public tools

| # | Feature | Public observation | Classification |
|---|---|---|---|
| X1 | AI Resume | A standalone AI resume generation/optimization landing feature. | Partially observed (dedicated page only) |
| X2 | Resume Summary Generator | Generates a resume summary from user inputs; listed as free. | Partially observed |
| X3 | Interview Practice | Mock interview practice UI with pacing/filler/tone metrics. | Partially observed (embedded demo) |

### 1.9 Explicitly **not accessible** for verification

- Authenticated scan creation, result persistence, scan history and rescan behaviour at `app.jobscan.co`.
- Live AI Optimize accept/reject, inline editing, compare mode and "download preserving original formatting".
- Resume Builder's real editing session, LinkedIn import, template rendering, PDF/DOCX files produced, autosave, account storage limits.
- Cover Letter live editor, template rendering, PDF output, and where the letter is persisted.
- Job Tracker, Chrome extension, Auto Apply, Interview Practice, LinkedIn Optimizer live outputs.
- All server-side algorithms, models, prompts, scoring weights beyond the tutorial FAQ, ATS-detection database, pricing enforcement.
- Any claim of accuracy, callback uplift, ATS compatibility, or interview outcomes.

---

## 2. User journeys observed

### 2.1 Scan → diagnose → optimize → rescan (core loop)

1. User opens Resume Scanner and provides a resume (PDF/DOCX upload or pasted text).
2. User pastes the target job description.
3. Product returns a Match Report: overall Match Rate `/100`, five category scores with issue counts, keyword list with frequency and highlighting, recruiter tips, formatting feedback when a file was uploaded, and an ATS-specific tip block.
4. User opens AI Optimize: left rail lists score and missing skills; clicking a missing skill moves to the relevant resume section with suggested phrasing; user accepts or rejects each suggestion; accepted changes build an optimized copy while the original remains.
5. User reviews Compare Mode (original vs optimized, before/after score), optionally edits manually or downloads the optimized resume as-is.
6. User rescans the optimized resume against the same job; scan history records the job and application status.
7. User may generate a cover letter from the same job/resume context or track the job.

### 2.2 Cover letter journey

1. Select a saved resume or upload one.
2. Paste the job description (benefits/legal text omitted by user).
3. Generate; review the letter in the editor.
4. Refine with rewrite options (shorter / more professional / achievements / skills match) and direct line edits.
5. Download PDF and/or keep the letter on the tracked job card.

### 2.3 Resume builder journey

1. Start blank, upload an existing resume for ATS conversion, or import from LinkedIn.
2. Pick a template.
3. Fill basic info, summary, work experience (with AI summary/bullet help after experience exists), education, skills (AI suggestions based on target title), and add optional sections.
4. Watch per-section ATS indicators and section-heading warnings.
5. Optionally use the conversational Resume Coach and accept/revise proposals.
6. Name the resume, save it as a base resume, duplicate/tailor it for jobs, and download PDF/DOCX.
7. View jobs matched to that resume with TOP MATCH/GOOD MATCH labels.

### 2.4 Job tracker journey

1. Add jobs manually or via scan/extension.
2. Move them through Saved → Applied → Interview → Offer / Rejected.
3. Attach resume/cover letter, schedule interview reminders, keep notes, generate thank-you notes, archive.

### 2.5 LinkedIn optimization journey

1. Provide LinkedIn URL and at least three job descriptions.
2. Review section checks and missing keywords (with frequency and placement).
3. Generate headline and About text and apply manually.

---

## 3. Functional specifications (as publicly described)

### 3.1 Match Report

- **Input:** resume file (PDF/DOCX) or resume text; job description text.
- **Outputs:**
  - overall match rate 0–100, described in the UI as an estimate (explicit non-ATS disclaimer);
  - category scores + issue counts for readability/searchability, keywords & skills, content strength, job match, formatting;
  - keyword/skill lists annotated with JD frequency, presence/absence, and contextual highlighting;
  - recruiter tips: measurable results, filler/negative phrases, word count guidance;
  - formatting/file diagnostics when a file is uploaded;
  - ATS-specific tips by employer ATS vendor.
- **Scoring behaviour publicly documented:** hard skills, education (only when advanced degree requested), job title, soft skills and other keywords influence the match rate; word count and measurable results do not; users can exclude individual skills from scoring and see recalculation; ML-predicted skills are shown but excluded from the score.
- **Persistence:** scan history and job/application status.

### 3.2 Optimization workspace

- Two-pane layout with score/skills on the left and editable resume text on the right.
- Section targeting from a missing skill, phrase suggestions (up to 3 per target), accept/reject per suggestion.
- Compare mode with before/after scores; manual edit mode; download of optimized resume; handoff to cover letter and tracker.
- Implied requirement: original resume content is retained separately from the optimized copy.

### 3.3 Cover letter

- Uses resume + job description; structured letter; 250–400 words, one page, simple single-column formatting; 8 named styles; rewrite presets and manual edits; PDF download; premium/trial positioning.

### 3.4 Builder

- Multiple starting points, 9 named templates, standard + optional sections, inline AI helpers, ATS section indicators, standard-heading warnings, base-resume manager with duplicate/tailor, PDF + DOCX export, resume-to-job matching labels.

### 3.5 Tracker / LinkedIn / other

- As described in §1.6–1.8; these are adjacent to the TalentSphere Resume Intelligence Engine scope and are used as context for navigation/integration decisions, not cloned.

---

## 4. Interface observations (public pages)

- **Visual language (observed only at a high level, not copied):** marketing pages use a light background, card-based feature sections, product screenshot carousels/tabs, score dials, colour-coded category bars, check/issue badges, and two-pane editor mock-ups with accept/reject buttons.
- **Match report UI:** big numeric score with colored ring/bar, five category rows with counts, tabbed detail sections, keyword chips, tip lists, a persistent primary CTA to optimize.
- **Optimize UI:** left rail score + skill list + tabs (Searchability / Skills / Recruiter Tips); right pane plain-text editor with highlighted issues; inline suggestion cards with two explicit actions (accept/reject); compare view with aligned before/after panes and score delta.
- **Builder UI:** left/main editor + right style/ATS panel, template thumbnails, section reorder controls, inline AI prompt buttons, download modal with naming step.
- **Accessibility/responsiveness of the real app:** **Not accessible for verification.**

---

## 5. Input / output requirements observed

| Flow | Inputs | Outputs | Constraints noted publicly |
|---|---|---|---|
| Scan | Resume PDF/DOCX or text; JD text | Match report, keyword analysis, tips, formatting checks | Explicit "estimate, not employer ATS score" disclaimer |
| Optimize | Resume + scan context + user accept/reject/edit actions | Optimized copy, changed suggestions, download | Original preserved; suggestions addressable per missing skill; up to 3 phrasing options |
| Cover letter | Saved/uploaded resume; JD text | Letter (PDF), saved to job card | 250–400 words, one page, 1-inch margins, 10.5–12 pt, single column, no tables/graphics |
| Builder | User-entered sections, template choice, optional import | Named base resume, PDF/DOCX, job-match labels | Standard section headings encouraged; ATS badge per section |
| Tracker | Job fields, attachments, status moves, notes, interviews | Pipeline state, reminders, thank-you notes | Five columns advertised |

---

## 6. Publicly observable AI/backend capabilities

- **Match analysis:** keyword/skill extraction from JD, resume parsing, structured checks and scoring; ML-predicted adjacent skills shown but excluded from the score (per tutorial).
- **Generative assistance:** phrasing suggestions for missing skills, AI resume bullets/summary, cover letter generation, list of rewrite presets, one-question-at-a-time resume coaching with accept/revise, LinkedIn headline/About generation, thank-you notes.
- **ATS detection:** company identifier → ATS vendor lookup, with vendor-specific tips.
- **Document handling:** PDF/DOCX upload parsing, PDF/DOCX generation for builder, PDF cover letters, formatting diagnostics from uploaded files.
- **Persistence:** scan history, base resumes, documents, tracked jobs, accounts, entitlement limits.
- **Unknown (not accessible):** model choice for each feature (only tutorial mentions GPT-4 for optimization), prompt designs, true scoring formulas, synonym taxonomy, accuracy metrics, rate limits, data-retention policy.

---

## 7. Dependencies, adjacent features and integration points

- **Resume source of truth:** a parsed resume/document store shared by Scanner, Optimize, Cover Letter and Builder.
- **Job source of truth:** a job/opportunity record or pasted JD feeding Scanner, Cover Letter, Builder job-match and Tracker.
- **Entitlements:** scan limits, premium feature gating (AI Optimize, cover letters, LinkedIn, Auto Apply credits), trial handling.
- **Auth/accounts:** all saved assets belong to an account.
- **Export pipeline:** server-side file rendering for PDF/DOCX.
- **Notifications/reminders:** Job Tracker interview reminders.
- **External services:** AI model provider, browser extension, LinkedIn profile import.

---

## 8. Gaps between public claims and observable evidence (what we must NOT copy or assume)

1. **No verified algorithmic detail** for the match rate beyond the tutorial's priority ordering; category weights, synonyms, thresholds and ML "predicted skills" are unrevealed. Any numerical weighting in TalentSphere must be original, documented and configurable.
2. **"3× more interview callbacks"**, ATS accuracy percentages, and template "ATS compatibility" are marketing claims with no independently observable evidence.
3. **Authenticated UI/UX details** (editors, autosave, compare mode, persistence, exports) are described by documentation/demo images only.
4. **Formatting preservation on download** is claimed but not verifiable publicly.
5. **Cover letter Word export** is not advertised; builder DOCX is advertised.
6. **"Resume Coach" AI interview UI** is only a demo screenshot; its real scope is unspecified.
7. **Jobscan branding, copy, template designs, icons, colours, layout, and any proprietary prompts** were not and must not be reused.

---

## 9. Recommended architecture implications (input to Phase 2)

- Build an **explainable deterministic scoring core** (fast, offline-capable, configurable weights, alias/synonym-aware) so live recalculation never depends on an AI call; layer optional AI extraction/generation around it with schema validation and no-invention guardrails.
- Treat **resume original vs parsed vs optimized** as distinct artefacts with immutable originals and version history; every AI proposal is a reviewable object with accept/reject.
- Keep a **persistent working context** (active CV/version, opportunity/JD, latest report, accepted proposals, cover letter) so the Career Agent can execute contextual commands across surfaces.
- Model **documents generically** (CV + cover letter) with a shared rendering/export layer and template registry; reuse existing TalentSphere templates and ATS-safe server renderers rather than creating a second export system.
- Make every JD input path (TalentSphere opportunity, pasted text, uploaded document, external URL with review) converge on one normalized **job snapshot** consumed by matching, optimization and cover letters.
- Preserve the **explicit disclaimer** ("TalentSphere estimate, not an employer ATS score") wherever the score is displayed, exported, or sent through the agent.
- Reuse TalentSphere's existing auth, PostgreSQL/SQLite models, private file storage, AI gateway (NVIDIA), entitlements and Career Agent rather than adding a new service or provider.
