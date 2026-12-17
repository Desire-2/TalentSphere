import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, ArrowUpRight, CheckCircle2, FileText, Send, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import {
  APPLICATION_STATUS_LABELS, careerApi, formatDate,
} from '../../services/career';
import { ErrorState, Modal, Spinner } from '../../components/career/ui';

const EDITABLE_STATUSES = ['draft', 'preparing', 'ready_for_review', 'approved'];
const STAGE_TRANSITIONS = {
  draft: ['preparing'],
  preparing: ['draft', 'ready_for_review'],
  ready_for_review: ['preparing', 'approved'],
  approved: ['ready_for_review'],
};

export default function ApplicationDetail() {
  const { kind, id } = useParams();
  const navigate = useNavigate();
  const [application, setApplication] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState('');
  const [coverLetter, setCoverLetter] = useState('');
  const [draftStatus, setDraftStatus] = useState('preparing');
  const [confirmWithdraw, setConfirmWithdraw] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await careerApi.getApplication(kind, id);
      setApplication(result.application);
      setCoverLetter(result.application.content.cover_letter || '');
      setDraftStatus(result.application.status === 'draft' ? 'preparing' : result.application.status);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [kind, id]);

  useEffect(() => { load(); }, [load]);

  const run = async (key, fn, successMessage) => {
    setBusy(key);
    try {
      await fn();
      if (successMessage) toast.success(successMessage);
      await load();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy('');
    }
  };

  const saveDraft = () => run('draft', async () => {
    await careerApi.saveDraft(kind, application.opportunity.ref_id, {
      cover_letter: coverLetter,
      status: EDITABLE_STATUSES.includes(draftStatus) ? draftStatus : undefined,
    });
  }, 'Draft saved.');

  const generate = (documentType) => run(documentType, async () => {
    const result = await careerApi.generateDocument({
      document_type: documentType,
      kind,
      ref_id: application.opportunity.ref_id,
    });
    navigate(`/career/documents/${result.document.id}`);
  });

  const submit = () => run('submit', async () => {
    await careerApi.submitApplication(kind, application.opportunity.ref_id);
  }, 'Application submitted inside AfriTech Bridge.');

  const withdraw = () => run('withdraw', async () => {
    await careerApi.withdrawApplication(kind, application.id, 'Withdrawn by the candidate from the application workspace.');
    setConfirmWithdraw(false);
  }, 'Application withdrawn.');

  if (loading) return <div className="flex justify-center py-24"><Spinner label="Loading application…" /></div>;
  if (error) return <ErrorState error={error} onRetry={load} />;
  if (!application) return null;

  const opportunity = application.opportunity;
  const editable = EDITABLE_STATUSES.includes(application.status);
  const isExternal = opportunity.apply?.mode === 'external';
  const stageOptions = Array.from(new Set([
    draftStatus,
    ...(STAGE_TRANSITIONS[application.status] || []),
  ]));
  const approvedDocuments = application.documents.filter((doc) => doc.status === 'approved');

  return (
    <div className="mx-auto max-w-[1050px]">
      <button type="button" className="career-btn career-btn-ghost career-btn-sm mb-5" onClick={() => navigate('/career/applications')}>
        <ArrowLeft size={15} />All applications
      </button>

      <header className="career-card mb-6 p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <span className="career-chip career-chip-navy">{application.status_label}</span>
            {application.channel === 'external_self_reported' && (
              <span className="career-chip career-chip-orange ml-2">Self-reported external</span>
            )}
            <h1 className="career-display mt-3 text-[30px] leading-tight text-[#0B1C3A]">{opportunity.title}</h1>
            <p className="mt-2 text-sm text-[#5D6B7E]">
              {opportunity.organization?.name} · started {formatDate(application.created_at)} · updated {formatDate(application.updated_at)}
            </p>
          </div>
          <Link to={opportunity.url} className="career-btn career-btn-outline career-btn-sm">
            View opportunity<ArrowUpRight size={15} />
          </Link>
        </div>
        <div className="mt-6 flex flex-wrap gap-3 border-t border-[#E3E1DC] pt-5">
          {editable && !isExternal && (
            <button type="button" className="career-btn career-btn-teal" onClick={submit} disabled={Boolean(busy)}>
              <Send size={16} />{busy === 'submit' ? 'Submitting…' : 'Submit application'}
            </button>
          )}
          {isExternal && opportunity.apply?.url && (
            <a href={opportunity.apply.url} target="_blank" rel="noreferrer noopener" className="career-btn career-btn-teal">
              Continue on provider site<ArrowUpRight size={16} />
            </a>
          )}
          <button type="button" className="career-btn career-btn-outline" onClick={() => generate('cv')} disabled={Boolean(busy)}>
            <FileText size={16} />New CV draft
          </button>
          <button type="button" className="career-btn career-btn-outline" onClick={() => generate('cover_letter')} disabled={Boolean(busy)}>
            <FileText size={16} />New cover letter
          </button>
          {!['withdrawn', 'rejected', 'accepted', 'archived'].includes(application.status) && (
            <button type="button" className="career-btn career-btn-danger ml-auto" onClick={() => setConfirmWithdraw(true)}>
              <Trash2 size={15} />Withdraw
            </button>
          )}
        </div>
      </header>

      <div className="grid gap-6 lg:grid-cols-[1fr_330px]">
        <div className="space-y-6">
          {editable && (
            <section className="career-card p-6">
              <h2 className="career-display text-xl text-[#0B1C3A]">Application content</h2>
              <p className="mt-1 text-sm text-[#5D6B7E]">Your edits stay private until you submit.</p>
              <div className="mt-4">
                <label className="career-label" htmlFor="cover_letter">Cover letter / statement</label>
                <textarea id="cover_letter" className="career-textarea min-h-[220px]" value={coverLetter} onChange={(event) => setCoverLetter(event.target.value)} placeholder="Write or generate a tailored cover letter, then edit it here." />
              </div>
              <div className="mt-4 flex flex-wrap items-end justify-between gap-3">
                <div>
                  <label className="career-label" htmlFor="draft_status">Preparation stage</label>
                  <select id="draft_status" className="career-select min-w-[220px]" value={draftStatus} onChange={(event) => setDraftStatus(event.target.value)}>
                    {stageOptions.map((value) => (
                      <option key={value} value={value}>{APPLICATION_STATUS_LABELS[value] || value}</option>
                    ))}
                  </select>
                </div>
                <button type="button" className="career-btn career-btn-primary" onClick={saveDraft} disabled={Boolean(busy)}>
                  {busy === 'draft' ? 'Saving…' : 'Save application draft'}
                </button>
              </div>
            </section>
          )}

          <section className="career-card p-6">
            <div className="flex items-center justify-between gap-3">
              <h2 className="career-display text-xl text-[#0B1C3A]">Documents for this application</h2>
              <span className="career-chip career-chip-teal">{approvedDocuments.length} approved</span>
            </div>
            {application.documents.length === 0 ? (
              <p className="mt-4 text-sm leading-relaxed text-[#5D6B7E]">
                No documents yet. Generate a tailored CV or cover letter; it will be created as a draft and will not be sent.
              </p>
            ) : (
              <ul className="mt-4 divide-y divide-[#E3E1DC]">
                {application.documents.map((document) => (
                  <li key={document.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                    <div>
                      <Link to={`/career/documents/${document.id}`} className="text-sm font-semibold text-[#0B1C3A] no-underline hover:underline">
                        {document.title} · v{document.version}
                      </Link>
                      <p className="mt-0.5 text-xs text-[#5D6B7E]">
                        {document.document_type.replace('_', ' ')} · {document.status} · updated {formatDate(document.updated_at)}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {document.status !== 'approved' && (
                        <button type="button" className="career-btn career-btn-teal career-btn-sm" onClick={() => run(`approve-${document.id}`, () => careerApi.approveDocument(document.id), 'Document approved.')}>
                          <CheckCircle2 size={14} />Approve
                        </button>
                      )}
                      <Link to={`/career/documents/${document.id}`} className="career-btn career-btn-outline career-btn-sm">Review</Link>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            <p className="career-help mt-4">
              Internal submission requires an approved CV{opportunity.apply?.requires_cover_letter ? ' and an approved cover letter' : ''} when the opportunity asks for them.
            </p>
          </section>

          {!editable && application.content.cover_letter && (
            <section className="career-card p-6">
              <h2 className="career-display text-xl text-[#0B1C3A]">Submitted content</h2>
              <p className="mt-4 whitespace-pre-wrap text-sm leading-relaxed text-[#33404F]">{application.content.cover_letter}</p>
            </section>
          )}
        </div>

        <aside className="space-y-5">
          <section className="career-card p-5">
            <h2 className="career-display text-lg text-[#0B1C3A]">Status timeline</h2>
            {application.timeline.length === 0 ? (
              <p className="mt-3 text-sm text-[#5D6B7E]">No status events recorded yet.</p>
            ) : (
              <div className="career-timeline mt-5">
                {application.timeline.map((event) => (
                  <div key={event.id} className="career-timeline-item">
                    <p className="text-sm font-semibold text-[#0B1C3A]">
                      {APPLICATION_STATUS_LABELS[event.to_status] || event.to_status}
                    </p>
                    <p className="mt-0.5 text-xs text-[#5D6B7E]">{formatDate(event.created_at)}</p>
                    {event.note && <p className="mt-1 text-xs leading-relaxed text-[#5D6B7E]">{event.note}</p>}
                    {event.metadata?.self_reported && <span className="career-chip career-chip-orange mt-2">Self-reported, unverified</span>}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="career-card p-5">
            <h2 className="career-display text-lg text-[#0B1C3A]">What happens next</h2>
            <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-[#5D6B7E]">
              <li>Only the employer can record review, shortlist, interview or offer decisions.</li>
              <li>You will see those decisions here and in your notifications.</li>
              <li>If you applied externally, the provider’s own portal remains the source of truth.</li>
            </ul>
          </section>
        </aside>
      </div>

      <Modal open={confirmWithdraw} onClose={() => setConfirmWithdraw(false)} title="Withdraw this application?">
        <p className="text-sm leading-relaxed text-[#5D6B7E]">
          This records your withdrawal in the timeline. It cannot be undone from the candidate workspace.
        </p>
        <div className="mt-6 flex justify-end gap-3">
          <button type="button" className="career-btn career-btn-outline" onClick={() => setConfirmWithdraw(false)}>Keep application</button>
          <button type="button" className="career-btn career-btn-danger" onClick={withdraw} disabled={busy === 'withdraw'}>
            {busy === 'withdraw' ? 'Withdrawing…' : 'Withdraw application'}
          </button>
        </div>
      </Modal>
    </div>
  );
}
