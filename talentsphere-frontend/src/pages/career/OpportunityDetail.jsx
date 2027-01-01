import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle, ArrowLeft, ArrowUpRight, CheckCircle2, ExternalLink, FileText,
  Flag, MessageSquareText, PenLine, Send,
} from 'lucide-react';
import { toast } from 'sonner';
import {
  APPLICATION_STATUS_LABELS, careerApi, formatDate,
} from '../../services/career';
import { useAuthStore } from '../../stores/authStore';
import {
  ApplyModeBadge, DefinitionList, EligibilityBadge, EmptyState, ErrorState,
  MatchScore, Modal, OpportunityFacts, SaveButton, Spinner, ShareOpportunity,
} from '../../components/career/ui';
import { opportunityDetailFacts, safeExternalUrl } from '../../components/career/presentation';
import { statusMeta } from '../../components/career/opportunityStatus';

/* Category field labels come from the same metadata the composer uses, so a
   detail row never shows a raw snake_case key. Fetched once per session. */
let fieldMetadataPromise = null;
function loadFieldMetadata() {
  if (!fieldMetadataPromise) {
    fieldMetadataPromise = careerApi.getTypes()
      .then((result) => result?.field_metadata || {})
      .catch(() => ({}));
  }
  return fieldMetadataPromise;
}

function plainDescription(value) {
  if (!value) return [];
  if (/<[a-z][\s\S]*>/i.test(value)) {
    const doc = new DOMParser().parseFromString(value, 'text/html');
    return (doc.body.textContent || '').split(/\n{2,}|\r?\n/).map((line) => line.trim()).filter(Boolean);
  }
  return value.split(/\n{2,}|\r?\n/).map((line) => line.trim()).filter(Boolean);
}

function MatchBreakdown({ match }) {
  if (!match) return null;
  const criteria = match.breakdown?.criteria || [];
  return (
    <section className="career-card p-6" aria-label="Match explanation">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="career-display text-xl text-[#0B1C3A]">Why this score</h2>
          <p className="mt-1 text-xs text-[#5D6B7E]">Criteria version {match.scoring_version} · relevance, not a prediction</p>
        </div>
        <EligibilityBadge status={match.eligibility_status} />
      </div>
      <p className="mt-4 text-sm leading-relaxed text-[#33404F]">{match.explanation}</p>
      <div className="mt-5 space-y-4">
        {criteria.map((criterion) => (
          <div key={criterion.key}>
            <div className="flex items-center justify-between gap-3 text-sm">
              <span className="font-semibold text-[#0B1C3A]">{criterion.label}</span>
              <span className="text-[#5D6B7E]">{criterion.points} / {criterion.weight}</span>
            </div>
            <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-[#E8E6E1]">
              <div className="h-full rounded-full bg-[#3ECFB2]" style={{ width: `${Math.round(criterion.ratio * 100)}%` }} />
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-[#5D6B7E]">{criterion.evidence}</p>
          </div>
        ))}
      </div>
      {match.missing_requirements?.length > 0 && (
        <div className="mt-6 rounded-xl bg-[#FDECEA] p-4">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-[#B42318]"><AlertTriangle size={16} />Requirements to check</h3>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-[#8F1D14]">
            {match.missing_requirements.map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
      )}
      {match.improvement_actions?.length > 0 && (
        <div className="mt-4 rounded-xl bg-[#E3F7F1] p-4">
          <h3 className="text-sm font-semibold text-[#0B1C3A]">How to improve your position</h3>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-[#33404F]">
            {match.improvement_actions.map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
      )}
    </section>
  );
}

export default function OpportunityDetail() {
  const { kind, id } = useParams();
  const navigate = useNavigate();
  const { isAuthenticated, user } = useAuthStore();
  const refId = Number(id);
  const [item, setItem] = useState(null);
  const [match, setMatch] = useState(null);
  const [application, setApplication] = useState(null);
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState('');
  const [modal, setModal] = useState(null);
  const [externalForm, setExternalForm] = useState({ note: '', evidence_url: '' });
  const [externalConfirmed, setExternalConfirmed] = useState(false);
  const [reportForm, setReportForm] = useState({ reason: 'Misleading information', details: '' });
  const [fieldMetadata, setFieldMetadata] = useState({});

  useEffect(() => {
    let active = true;
    loadFieldMetadata().then((metadata) => { if (active) setFieldMetadata(metadata); });
    return () => { active = false; };
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await careerApi.getOpportunity(kind, refId);
      const opportunity = data.opportunity;
      setItem(opportunity);
      const isPreview = opportunity?.is_open === false;
      if (isPreview) {
        setMatch(null);
        setApplication(null);
        setDocuments([]);
      } else if (isAuthenticated && (user?.role === 'job_seeker' || user?.role === 'admin')) {
        const [matchResult, applications, docs] = await Promise.allSettled([
          careerApi.getMatch(kind, refId),
          careerApi.getApplications(),
          careerApi.getDocuments({ kind, ref_id: refId }),
        ]);
        if (matchResult.status === 'fulfilled') setMatch(matchResult.value.match);
        if (applications.status === 'fulfilled') {
          setApplication(applications.value.items.find((app) => app.opportunity.ref_id === refId && app.kind === kind) || null);
        }
        if (docs.status === 'fulfilled') setDocuments(docs.value.items.filter((doc) => doc.status !== 'archived'));
      }
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [kind, refId, isAuthenticated, user?.role]);

  useEffect(() => { load(); }, [load]);

  const paragraphs = useMemo(() => plainDescription(item?.description), [item?.description]);

  const prepare = async () => {
    if (!isAuthenticated) return navigate('/login', { state: { from: { pathname: item.url } } });
    setBusy('prepare');
    try {
      const result = await careerApi.saveDraft(kind, refId, {
        status: !application || application.status === 'draft' ? 'preparing' : undefined,
      });
      toast.success('Application workspace ready.');
      navigate(`/career/applications/${kind}/${result.application.id}`);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy('');
    }
  };

  const generate = async (documentType) => {
    setBusy(documentType);
    try {
      const result = await careerApi.generateDocument({ document_type: documentType, kind, ref_id: refId });
      setDocuments((current) => [result.document, ...current]);
      toast.success(`${documentType === 'cv' ? 'CV' : 'Cover letter'} draft created. Review and approve it before submitting.`);
      navigate(`/career/documents/${result.document.id}`);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy('');
    }
  };

  const submit = async () => {
    setBusy('submit');
    try {
      const result = await careerApi.submitApplication(kind, refId);
      setApplication(result.application);
      toast.success('Application submitted inside AfriTech Bridge.');
      navigate(`/career/applications/${kind}/${result.application.id}`);
    } catch (err) {
      if (err.status === 409 && err.data?.external) {
        setModal('external');
      } else {
        toast.error(err.message);
      }
    } finally {
      setBusy('');
    }
  };

  const recordExternal = async (event) => {
    event.preventDefault();
    if (!externalConfirmed || (!externalForm.note.trim() && !externalForm.evidence_url.trim())) return;
    setBusy('external');
    try {
      const result = await careerApi.recordExternalSubmission(kind, refId, {
        note: externalForm.note.trim(),
        evidence_url: externalForm.evidence_url.trim(),
      });
      setApplication(result.application);
      setModal(null);
      setExternalConfirmed(false);
      toast.success('Recorded as your own external application. It is marked self-reported.');
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy('');
    }
  };

  const report = async (event) => {
    event.preventDefault();
    setBusy('report');
    try {
      await careerApi.reportOpportunity(kind, refId, reportForm);
      setModal(null);
      toast.success('Thank you. The report has been recorded for review.');
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy('');
    }
  };

  if (loading) return <div className="flex justify-center py-24"><Spinner label="Loading opportunity…" /></div>;
  if (error) return <ErrorState error={error} onRetry={load} />;
  if (!item) return <EmptyState title="Opportunity not found" description="It may have closed or been removed." />;

  const requiredSkills = item.requirements?.skills || [];
  const isPreview = item.is_open === false;
  const previewStatus = statusMeta(item.status === 'published' ? 'expired' : item.status);
  const isCandidate = !isPreview && isAuthenticated && (user?.role === 'job_seeker' || user?.role === 'admin');
  const approvedCv = documents.some((doc) => doc.document_type === 'cv' && doc.status === 'approved');
  const approvedLetter = documents.some((doc) => doc.document_type === 'cover_letter' && doc.status === 'approved');
  const isExternal = item.apply?.mode === 'external';
  const applyUrl = safeExternalUrl(item.apply?.url);
  const sourceUrl = safeExternalUrl(item.source?.url);
  const evidenceUrl = externalForm.evidence_url.trim();
  const evidenceValid = !evidenceUrl || Boolean(safeExternalUrl(evidenceUrl));
  const canRecordExternal = externalConfirmed
    && evidenceValid
    && Boolean(externalForm.note.trim() || evidenceUrl);
  const canApply = !application || ['draft', 'preparing', 'ready_for_review', 'approved'].includes(application.status);

  const trackExternalClick = () => {
    if (!isAuthenticated || user?.role !== 'job_seeker') return;
    careerApi.trackExternalApplyClick(kind, refId).catch(() => {});
  };

  return (
    <div className="mx-auto max-w-[1100px] px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
      <button type="button" className="career-btn career-btn-ghost career-btn-sm mb-5" onClick={() => navigate(-1)}>
        <ArrowLeft size={15} />Back to results
      </button>

      {isPreview && (
        <div className="mb-5 flex items-start gap-3 rounded-xl border border-[#E5C07B] bg-[#FFF8E6] px-4 py-3 text-sm text-[#6B4E16]">
          <AlertTriangle size={18} className="mt-0.5 shrink-0" />
          <p>
            <strong className="font-semibold">Preview only.</strong> This listing is not public
            (status: {previewStatus.label}), so only the owning organisation and admins can see it.
            Candidate actions such as saving, matching, applying and reporting are hidden.
          </p>
        </div>
      )}

      <header className="career-card mb-6 p-6 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-5">
          <div className="min-w-0 max-w-2xl">
            <div className="flex flex-wrap items-center gap-2">
              <span className="career-chip career-chip-navy">{item.opportunity_type_label}</span>
              {isPreview && (
                <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${previewStatus.chip}`}>
                  {previewStatus.label}
                </span>
              )}
              {item.source?.verified && <span className="career-chip career-chip-teal">Verified source</span>}
              {item.source?.is_external && <span className="career-chip career-chip-outline">External listing</span>}
            </div>
            <h1 className="career-display mt-4 text-[32px] leading-[1.1] text-[#0B1C3A] sm:text-[40px]">{item.title}</h1>
            <p className="mt-3 text-[15px] text-[#5D6B7E]">
              {item.organization?.name || 'Organisation not listed'}
              {item.organization?.is_verified && <CheckCircle2 size={15} className="ml-1.5 inline text-[#1F9C86]" />}
            </p>
            <div className="mt-4 flex flex-wrap gap-x-5 gap-y-2 text-sm text-[#5D6B7E]">
              <span>{item.location?.display}</span>
              <span>{item.compensation?.display}</span>
              <span>Deadline: {formatDate(item.deadline)}</span>
              <span>Listed {formatDate(item.posted_at)}</span>
            </div>
          </div>
          <div className="flex flex-col items-end gap-3">
            {match && <MatchScore match={match} />}
            {match && <EligibilityBadge status={match.eligibility_status} compact />}
            {!isPreview && (
              <>
                <SaveButton item={item} onChange={(saved, err) => err ? toast.error(err.message) : toast.success(saved ? 'Saved.' : 'Removed from saved.')} />
                <ShareOpportunity item={item} />
              </>
            )}
          </div>
        </div>
        <div className={isPreview ? 'hidden' : 'mt-7 flex flex-wrap gap-3 border-t border-[#E3E1DC] pt-6'}>
          {!isAuthenticated && (
            <Link
              to="/login"
              state={{ from: { pathname: item.url } }}
              className="career-btn career-btn-primary"
            >
              Sign in to save, match and apply
            </Link>
          )}
          {isAuthenticated && !isCandidate && !isPreview && (
            <p className="w-full rounded-xl bg-[#F1EFEB] px-4 py-3 text-sm text-[#5D6B7E]">
              Matching, documents and applications are available to candidate accounts.
            </p>
          )}
          {isCandidate && application && (
            <Link to={`/career/applications/${kind}/${application.id}`} className="career-btn career-btn-primary">
              Open application · {APPLICATION_STATUS_LABELS[application.status] || application.status}
            </Link>
          )}
          {isCandidate && !application && (
            <button type="button" className="career-btn career-btn-primary" onClick={prepare} disabled={busy === 'prepare'}>
              <PenLine size={16} />{busy === 'prepare' ? 'Preparing…' : 'Prepare my application'}
            </button>
          )}
          {isCandidate && canApply && !isExternal && (
            <button type="button" className="career-btn career-btn-teal" onClick={submit} disabled={busy === 'submit'}>
              <Send size={16} />{busy === 'submit' ? 'Submitting…' : 'Submit application'}
            </button>
          )}
          {!isPreview && isExternal && applyUrl && (
            <a href={applyUrl} target="_blank" rel="noopener noreferrer" className="career-btn career-btn-teal" onClick={trackExternalClick}>
              Apply on Official Website<ArrowUpRight size={16} /><span className="sr-only"> (opens in a new tab)</span>
            </a>
          )}
          {!isPreview && isExternal && !applyUrl && item.apply?.email && (
            <a href={`mailto:${encodeURIComponent(item.apply.email)}`} className="career-btn career-btn-teal">
              Apply by email<Send size={16} />
            </a>
          )}
          {isCandidate && isExternal && (
            <button type="button" className="career-btn career-btn-outline" onClick={() => { setExternalConfirmed(false); setModal('external'); }}>
              I applied — record it
            </button>
          )}
          {isCandidate && (
            <button
              type="button"
              className="career-btn career-btn-outline"
              onClick={() => navigate('/career/agent', { state: { opportunity: { kind, ref_id: refId, title: item.title }, prompt: `Why is ${item.title} a good fit for me, and what should I improve?` } })}
            >
              <MessageSquareText size={16} />Ask the agent
            </button>
          )}
        </div>
        {!isPreview && isExternal && (
          <p className="mt-4 rounded-xl bg-[#FDEEE2] px-4 py-3 text-xs leading-relaxed text-[#8A4A16]">
            Opening the official website does not submit an application, and AfriTech Bridge cannot confirm receipt.
            Only you can record that you applied — that record is always labelled self-reported.
          </p>
        )}
      </header>

      <div className="grid gap-6 lg:grid-cols-[1fr_330px]">
        <div className="space-y-6">
          <section className="career-card p-6 sm:p-8">
            <h2 className="career-display text-2xl text-[#0B1C3A]">About this opportunity</h2>
            <OpportunityFacts item={item} limit={4} />
            <div className="career-prose mt-4">
              {paragraphs.map((paragraph, index) => <p key={index}>{paragraph}</p>)}
            </div>
          </section>

          <section className="career-card p-6 sm:p-8">
            <h2 className="career-display text-2xl text-[#0B1C3A]">Requirements</h2>
            {requiredSkills.length > 0 && (
              <div className="mt-4 flex flex-wrap gap-2">
                {requiredSkills.map((skill) => <span key={skill} className="career-chip career-chip-navy">{skill}</span>)}
              </div>
            )}
            <div className="mt-6">
              <DefinitionList items={[
                { label: 'Experience', value: item.requirements?.years_experience_min ? `${item.requirements.years_experience_min}+ years` : 'Not specified' },
                { label: 'Education', value: item.requirements?.education_level || item.requirements?.study_level },
                { label: 'Field', value: item.requirements?.field_of_study },
                { label: 'Eligibility', value: item.requirements?.eligibility_summary },
                { label: 'Nationality', value: (item.requirements?.nationality_requirements || []).join(', ') },
                { label: 'Minimum GPA', value: item.requirements?.min_gpa },
                { label: 'Maximum age', value: item.requirements?.max_age },
                { label: 'Work mode', value: item.location?.type },
              ]} />
            </div>
            {Object.keys(item.details || {}).length > 0 && (
              <div className="mt-6 border-t border-[#E3E1DC] pt-5">
                <h3 className="career-section-title mb-4">{item.opportunity_type_label} details</h3>
                <DefinitionList items={opportunityDetailFacts(item, fieldMetadata)} />
              </div>
            )}
          </section>

          {!isPreview && (match ? <MatchBreakdown match={match} /> : (
            <section className="career-card p-6 text-sm leading-relaxed text-[#5D6B7E]">
              Sign in with a candidate account to see your personalised, explainable match for this opportunity.
            </section>
          ))}
        </div>

        <aside className="space-y-5">
          {!isPreview && (
            <>
              <section className="career-card p-5">
                <h2 className="career-display text-lg text-[#0B1C3A]">Application checklist</h2>
                <ul className="mt-4 space-y-3 text-sm">
                  <li className="flex items-center justify-between gap-2">
                    <span>Tailored CV</span>
                    <span className={`career-chip ${approvedCv ? 'career-chip-teal' : ''}`}>{approvedCv ? 'Approved' : documents.some((d) => d.document_type === 'cv') ? 'Draft' : 'Missing'}</span>
                  </li>
                  <li className="flex items-center justify-between gap-2">
                    <span>Cover letter</span>
                    <span className={`career-chip ${approvedLetter ? 'career-chip-teal' : ''}`}>{approvedLetter ? 'Approved' : documents.some((d) => d.document_type === 'cover_letter') ? 'Draft' : 'Missing'}</span>
                  </li>
                  <li className="flex items-center justify-between gap-2">
                    <span>Application record</span>
                    <span className="career-chip">{application ? APPLICATION_STATUS_LABELS[application.status] : 'Not started'}</span>
                  </li>
                </ul>
                <div className="mt-5 space-y-2">
                  <button type="button" className="career-btn career-btn-outline career-btn-sm w-full" onClick={() => generate('cv')} disabled={Boolean(busy)}>
                    <FileText size={14} />{busy === 'cv' ? 'Drafting…' : 'Draft tailored CV'}
                  </button>
                  <button type="button" className="career-btn career-btn-outline career-btn-sm w-full" onClick={() => generate('cover_letter')} disabled={Boolean(busy)}>
                    <FileText size={14} />{busy === 'cover_letter' ? 'Drafting…' : 'Draft cover letter'}
                  </button>
                </div>
                <p className="career-help mt-3">Documents are generated only from facts in your profile. Drafts are never submitted.</p>
              </section>

            </>
          )}

          <section className="career-card p-5">
            <h2 className="career-display text-lg text-[#0B1C3A]">How to apply</h2>
            <div className="mt-3"><ApplyModeBadge item={item} /></div>
            {item.apply?.instructions ? (
              <p className="mt-3 text-sm leading-relaxed text-[#33404F]">{item.apply.instructions}</p>
            ) : (
              <p className="mt-3 text-sm leading-relaxed text-[#5D6B7E]">
                {isExternal
                  ? 'Follow the instructions on the official website. No application is sent through AfriTech Bridge.'
                  : 'Complete the application through AfriTech Bridge. Nothing is sent before you submit it.'}
              </p>
            )}
            {!isPreview && applyUrl && (
              <a href={applyUrl} target="_blank" rel="noopener noreferrer" className="mt-3 inline-flex items-center gap-1.5 break-all text-sm font-semibold text-[#146B5C] hover:underline">
                Official application page <ExternalLink size={14} className="shrink-0" />
              </a>
            )}
            {item.apply?.email && (
              <p className="mt-2 break-all text-sm text-[#5D6B7E]">Application email: {item.apply.email}</p>
            )}
            {!isPreview && !isExternal && !item.apply?.url && !item.apply?.email && (
              <p className="mt-3 text-xs text-[#5D6B7E]">Use the application actions above to prepare and submit.</p>
            )}
          </section>

          <section className="career-card p-5">
            <h2 className="career-display text-lg text-[#0B1C3A]">Source & trust</h2>
            <div className="mt-3 space-y-2 text-sm text-[#5D6B7E]">
              <p>Source: {item.source?.name || 'AfriTech Bridge'}</p>
              <p>External listing: {item.source?.is_external ? 'Yes' : 'No'}</p>
              <p>Verified source: {item.source?.verified ? 'Yes' : 'Not verified'}</p>
              {sourceUrl && (
                <a href={sourceUrl} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-semibold text-[#146B5C] hover:underline">
                  View original posting <ArrowUpRight size={14} />
                </a>
              )}
              {sourceUrl && <p className="text-xs">This is where the listing was found; it is not necessarily the application page.</p>}
            </div>
            {!isPreview && (
              <button type="button" className="career-btn career-btn-ghost career-btn-sm mt-4 !px-0 text-[#B42318]" onClick={() => setModal('report')}>
                <Flag size={14} />Report this opportunity
              </button>
            )}
          </section>
        </aside>
      </div>

      <Modal open={modal === 'external'} onClose={() => setModal(null)} title="Record an external application">
        <form onSubmit={recordExternal} className="space-y-4">
          <p className="text-sm leading-relaxed text-[#5D6B7E]">
            This records <strong>your own statement</strong> that you applied. Opening the official website is not counted as an
            application, and this record does not verify that the provider received it or notify the employer.
          </p>
          {applyUrl && (
            <a href={applyUrl} target="_blank" rel="noopener noreferrer" className="career-btn career-btn-outline w-full justify-center">
              Open official website <ArrowUpRight size={15} /><span className="sr-only"> (opens in a new tab)</span>
            </a>
          )}
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-[#E3E1DC] bg-white px-4 py-3 text-sm text-[#33404F]">
            <input
              type="checkbox"
              className="mt-0.5 h-4 w-4 shrink-0 accent-[#0B1C3A]"
              checked={externalConfirmed}
              onChange={(event) => setExternalConfirmed(event.target.checked)}
            />
            <span>I completed this application on the official website.</span>
          </label>
          <div>
            <label className="career-label" htmlFor="evidence_url">Confirmation link (optional)</label>
            <input id="evidence_url" className="career-input" type="url" placeholder="https://…" value={externalForm.evidence_url} onChange={(event) => setExternalForm({ ...externalForm, evidence_url: event.target.value })} />
            {!evidenceValid && <p className="career-help !text-[#B42318]">Use a public http(s) link, or leave this blank and write a note instead.</p>}
          </div>
          <div>
            <label className="career-label" htmlFor="external_note">Note</label>
            <textarea id="external_note" className="career-textarea" placeholder="Example: submitted on the provider portal on 13 December; confirmation email received." value={externalForm.note} onChange={(event) => setExternalForm({ ...externalForm, note: event.target.value })} />
            <p className="career-help">A link or a note is required so this is clearly your attestation.</p>
          </div>
          <button type="submit" className="career-btn career-btn-primary w-full" disabled={busy === 'external' || !canRecordExternal}>
            {busy === 'external' ? 'Recording…' : 'Record as self-reported'}
          </button>
        </form>
      </Modal>

      <Modal open={modal === 'report'} onClose={() => setModal(null)} title="Report this opportunity">
        <form onSubmit={report} className="space-y-4">
          <div>
            <label className="career-label" htmlFor="report_reason">Reason</label>
            <select id="report_reason" className="career-select" value={reportForm.reason} onChange={(event) => setReportForm({ ...reportForm, reason: event.target.value })}>
              {['Misleading information', 'Expired or closed', 'Scam or payment request', 'Discriminatory requirements', 'Broken application link', 'Other'].map((reason) => <option key={reason}>{reason}</option>)}
            </select>
          </div>
          <div>
            <label className="career-label" htmlFor="report_details">Details</label>
            <textarea id="report_details" className="career-textarea" value={reportForm.details} onChange={(event) => setReportForm({ ...reportForm, details: event.target.value })} placeholder="What should the review team check?" />
          </div>
          <button type="submit" className="career-btn career-btn-primary w-full" disabled={busy === 'report'}>Submit report</button>
        </form>
      </Modal>
    </div>
  );
}
