import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Check, RefreshCw, Save, Wand2, X } from 'lucide-react';
import { toast } from 'sonner';
import { resumeIntelligenceService } from '../../../services/resumeIntelligenceService';
import { RiBar, RiError, RiScoreRing, RiSpinner, formatRiDate, scoreToneClass, toneForScore } from '../../../components/resume-intelligence/ui';
import '../../../styles/resume-intelligence.css';

const STATUS_PILL = {
  PROPOSED: 'ri-pill-orange',
  ACCEPTED: 'ri-pill-green',
  REJECTED: 'ri-pill-red',
  pending: 'ri-pill-orange',
  accepted: 'ri-pill-green',
  rejected: 'ri-pill-red',
};

const SECTIONS = ['summary', 'skills', 'technical_skills', 'experience', 'education', 'projects', 'certifications', 'headline'];

export default function OptimizationStudioPage() {
  const { id } = useParams();
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const isNew = !id || id === 'new';
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState(null);
  const [session, setSession] = useState(null);
  const [docs, setDocs] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [form, setForm] = useState({
    resume_document_id: search.get('resume') || '',
    job_snapshot_id: search.get('job') || '',
    match_report_id: search.get('match') || '',
  });
  const [manual, setManual] = useState({ section: 'summary', instruction: '', replacement: '' });
  const [opportunityNote, setOpportunityNote] = useState(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [d, j] = await Promise.all([
        resumeIntelligenceService.listDocuments({ document_type: 'RESUME' }).catch(() => ({ documents: [] })),
        resumeIntelligenceService.listJobs().catch(() => ({ snapshots: [], jobs: [] })),
      ]);
      setDocs((d?.documents || d?.items || []).filter((x) => x.document_type !== 'COVER_LETTER'));
      setJobs(j?.jobs || j?.snapshots || j?.items || []);
      if (!isNew) {
        const res = await resumeIntelligenceService.getOptimization(id);
        setSession(res?.session || res?.optimization || res);
      }
    } catch (e) { setError(e); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [id]); // eslint-disable-line

  // Deep link from an opportunity page: ?opportunity=job&opportunity_ref=123
  const oppKind = search.get('opportunity');
  const oppRef = search.get('opportunity_ref') || search.get('ref');
  useEffect(() => {
    if (!isNew || !oppRef) return undefined;
    let active = true;
    (async () => {
      try {
        const snap = await resumeIntelligenceService.createJobSnapshot({
          source_type: 'OPPORTUNITY',
          opportunity_kind: oppKind || 'job',
          opportunity_ref_id: Number(oppRef),
        });
        const s = snap?.snapshot || snap;
        if (active && s?.id) {
          setForm((f) => (f.job_snapshot_id ? f : { ...f, job_snapshot_id: String(s.id) }));
          setOpportunityNote(s);
        }
      } catch { /* non-fatal: the user can pick a job manually */ }
    })();
    return () => { active = false; };
  }, [isNew, oppRef, oppKind]);

  const refresh = async () => {
    if (isNew) return;
    try {
      const res = await resumeIntelligenceService.getOptimization(id);
      setSession(res?.session || res?.optimization || res);
    } catch (e) { toast.error(e.message || 'Could not refresh session.'); }
  };

  const create = async (e) => {
    e?.preventDefault();
    if (!form.resume_document_id || !form.job_snapshot_id) { toast.error('Select a CV and a job description.'); return; }
    setBusy('create');
    try {
      const payload = {
        document_id: Number(form.resume_document_id),
        job_snapshot_id: Number(form.job_snapshot_id),
        generate: true,
        use_ai: true,
      };
      if (form.match_report_id) payload.match_report_id = Number(form.match_report_id);
      const res = await resumeIntelligenceService.createOptimization(payload);
      const s = res?.session || res?.optimization || res;
      toast.success('Optimization session ready.');
      if (s?.id) navigate(`/career/resume-intelligence/optimize/${s.id}`, { replace: true });
      else setSession(s);
    } catch (e) { toast.error(e.message || 'Could not start optimization.'); }
    finally { setBusy(''); }
  };

  const decide = async (proposalId, action) => {
    setBusy(`${action}-${proposalId}`);
    try {
      const res = await resumeIntelligenceService.decideOptimization(id, { proposal_id: proposalId, action });
      setSession(res?.session || res?.optimization || session);
      await refresh();
    } catch (e) { toast.error(e.message || 'Action failed.'); }
    finally { setBusy(''); }
  };

  const generateMore = async () => {
    setBusy('generate');
    try {
      const res = await resumeIntelligenceService.generateOptimizationProposals(id, { use_ai: true });
      setSession(res?.session || session);
      toast.success(`Generated ${res?.created || 0} new suggestion(s).`);
      await refresh();
    } catch (e) { toast.error(e.message || 'Could not generate suggestions.'); }
    finally { setBusy(''); }
  };

  const applyManual = async () => {
    if (!manual.replacement.trim()) { toast.error('Enter the replacement text.'); return; }
    setBusy('manual');
    try {
      const payload = manual.section === 'headline'
        ? { edit: { target: { kind: 'header_field', field: 'professional_title' }, text: manual.replacement } }
        : {
          edit: {
            target: { kind: 'section_text', section_type: manual.section, section_title: manual.section.replace(/_/g, ' ') },
            text: manual.replacement,
          },
          section_title: manual.section,
        };
      await resumeIntelligenceService.manualOptimization(id, payload);
      toast.success('Manual edit applied to the draft.');
      setManual({ ...manual, instruction: '', replacement: '' });
      await refresh();
    } catch (e) { toast.error(e.message || 'Could not apply manual edit.'); }
    finally { setBusy(''); }
  };

  const recalc = async () => {
    setBusy('recalc');
    try {
      const res = await resumeIntelligenceService.recalcOptimization(id);
      setSession(res?.session || session);
      toast.success('Score recalculated.');
      await refresh();
    } catch (e) { toast.error(e.message || 'Could not recalculate.'); }
    finally { setBusy(''); }
  };

  const commit = async () => {
    setBusy('commit');
    try {
      const res = await resumeIntelligenceService.commitOptimization(id, { target: 'new_document' });
      toast.success('Optimized CV version saved.');
      const doc = res?.document || res?.optimized_document;
      if (doc?.id) navigate(`/career/resume-intelligence/cv/${doc.id}`);
      else await refresh();
    } catch (e) { toast.error(e.message || 'Could not save optimized version.'); }
    finally { setBusy(''); }
  };

  if (loading) return <div className="ri-page"><RiSpinner label="Loading optimization studio…" /></div>;
  if (error) return <div className="ri-page"><RiError error={error} onRetry={load} /></div>;

  if (isNew) {
    return (
      <div className="ri-page">
        <Link to="/career/resume-intelligence" className="ri-btn ri-btn-ghost ri-btn-sm" style={{ paddingLeft: 0 }}><ArrowLeft size={14} /> Resume Intelligence</Link>
        <div className="ri-hero" style={{ marginTop: 10 }}>
          <p className="ri-kicker">Optimization studio</p>
          <h1>Improve the CV with evidence, not guesswork.</h1>
          <p>Review every suggestion before it is applied. Accepted changes create a new version and never overwrite the original silently.</p>
        </div>
        <div className="ri-card" style={{ marginTop: 16, maxWidth: 860 }}>
          {opportunityNote && (
            <div className="ri-info" style={{ marginBottom: 12 }}>
              Linked to your TalentSphere opportunity: <strong>{opportunityNote.title || opportunityNote.opportunity_title || `#${oppRef}`}</strong>
              {opportunityNote.company ? ` at ${opportunityNote.company}` : ''}. The job description was saved from the listing.
            </div>
          )}
          <form className="ri-stack" onSubmit={create}>
            <div className="ri-field"><label>CV document</label><select className="ri-select" value={form.resume_document_id} onChange={(e)=>setForm({...form,resume_document_id:e.target.value})}><option value="">Select a CV…</option>{docs.map(d=><option key={d.id} value={d.id}>{d.title || d.name || `CV #${d.id}`}</option>)}</select></div>
            <div className="ri-field"><label>Job description</label><select className="ri-select" value={form.job_snapshot_id} onChange={(e)=>setForm({...form,job_snapshot_id:e.target.value})}><option value="">Select a job…</option>{jobs.map(j=><option key={j.id} value={j.id}>{j.title || 'Untitled role'}{(j.company_name || j.company) ? ` — ${j.company_name || j.company}` : ''}</option>)}</select></div>
            <div className="ri-field"><label>Match report (optional)</label><input className="ri-input" value={form.match_report_id} onChange={(e)=>setForm({...form,match_report_id:e.target.value})} placeholder="Match report ID" /></div>
            <div className="ri-row"><button type="submit" className="ri-btn ri-btn-primary" disabled={busy==='create'}><Wand2 size={15} />{busy==='create'?'Starting…':'Start optimization'}</button></div>
          </form>
        </div>
      </div>
    );
  }

  const s = session || {};
  const suggestions = s.proposals || s.suggestions || [];
  const before = s.before_score ?? s.original_score ?? s.score_before ?? 0;
  const after = s.after_score ?? s.current_score ?? s.score_after ?? before;
  const delta = after - before;
  const working = s.working_content || s.optimized_content || s.current_document?.structured_content || {};
  const workingText = typeof working === 'string' ? working
    : [working?.header?.name, working?.header?.professional_title, ...(working?.sections || []).map((sec) => `${sec.title || sec.type}\n${(sec.entries || []).map((entry) => [entry.heading, entry.subheading, entry.dates, entry.text, ...(entry.bullets || []).map((b) => `• ${b.text || b}`)].filter(Boolean).join('\n')).join('\n')}`)].filter(Boolean).join('\n\n');
  const categoryScores = (s.after_report || s.before_report || {}).categories || {};

  return (
    <div className="ri-page">
      <div className="ri-row-between" style={{ marginBottom: 16 }}>
        <div>
          <Link to="/career/resume-intelligence" className="ri-btn ri-btn-ghost ri-btn-sm" style={{ paddingLeft: 0 }}><ArrowLeft size={14} /> Resume Intelligence</Link>
          <p className="ri-kicker" style={{ color: '#1F9C86', marginTop: 8 }}>Optimization studio</p>
          <h1 className="career-display" style={{ fontSize: 30, color: '#0B1C3A', margin: '4px 0 4px' }}>{s.job_title || 'CV optimization'}</h1>
          <p className="ri-small ri-muted">{s.job_company || s.company_name || 'Target role'} · {formatRiDate(s.created_at)} · Original is preserved until you save a version.</p>
        </div>
        <div className="ri-row">
          <button type="button" className="ri-btn ri-btn-outline" onClick={generateMore} disabled={busy==='generate'}><Wand2 size={15} />{busy==='generate'?'Generating…':'Generate suggestions'}</button>
          <button type="button" className="ri-btn ri-btn-outline" onClick={recalc} disabled={busy==='recalc'}><RefreshCw size={15} />{busy==='recalc'?'Recalculating…':'Recalculate score'}</button>
          <button type="button" className="ri-btn ri-btn-primary" onClick={commit} disabled={busy==='commit'}><Save size={15} />{busy==='commit'?'Saving…':'Save optimized version'}</button>
        </div>
      </div>

      <div className="ri-grid ri-grid-3" style={{ marginBottom: 16 }}>
        <div className="ri-card"><div className="ri-row" style={{ gap: 14 }}><RiScoreRing score={before} size={72} /><div><div className="ri-stat-label">Original score</div><div style={{ fontSize: 22, fontWeight: 800, color: '#0B1C3A' }}>{Math.round(before)}</div></div></div></div>
        <div className="ri-card"><div className="ri-row" style={{ gap: 14 }}><RiScoreRing score={after} size={72} /><div><div className="ri-stat-label">Current score</div><div style={{ fontSize: 22, fontWeight: 800, color: '#0B1C3A' }}>{Math.round(after)}</div><div className={`ri-small ${scoreToneClass(after)}`} style={{ color: delta >= 0 ? '#1E7A45' : '#B42318' }}>{delta >= 0 ? '+' : ''}{Number(delta || 0).toFixed(1)} points</div></div></div></div>
        <div className="ri-card">
          <div className="ri-stat-label">Suggestion status</div>
          <div className="ri-row" style={{ marginTop: 10, flexWrap: 'wrap' }}>
            <span className="ri-pill ri-pill-orange">{suggestions.filter(x=>x.status==='PROPOSED' || x.status==='pending').length} pending</span>
            <span className="ri-pill ri-pill-green">{suggestions.filter(x=>x.status==='ACCEPTED' || x.status==='accepted').length} accepted</span>
            <span className="ri-pill ri-pill-red">{suggestions.filter(x=>x.status==='REJECTED' || x.status==='rejected').length} rejected</span>
          </div>
          {s.ai?.quota_exhausted && <div className="ri-warn" style={{ marginTop: 12 }}>AI quota was limited; deterministic suggestions were used where possible.</div>}
        </div>
      </div>

      {Object.keys(categoryScores).length > 0 && (
        <div className="ri-card" style={{ marginBottom: 16 }}>
          <h2 className="ri-card-title">Score categories</h2>
          <div className="ri-grid ri-grid-2" style={{ marginTop: 12 }}>
            {Object.entries(categoryScores).map(([key, payload]) => (
              <div key={key}>
                <div className="ri-row-between" style={{ marginBottom: 6 }}>
                  <span className="ri-small" style={{ fontWeight: 600, color: '#0B1C3A', textTransform: 'capitalize' }}>{payload?.label || key.replace(/_/g, ' ')}</span>
                  <span className="ri-small ri-muted">{Math.round(payload?.score ?? 0)}</span>
                </div>
                <RiBar value={payload?.score ?? 0} tone={toneForScore(payload?.score ?? 0)} />
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="ri-two-col">
        <div className="ri-stack">
          <div className="ri-card">
            <h2 className="ri-card-title">Suggestions</h2>
            <p className="ri-card-sub">Accept, reject, or use manual edit. Suggestions are grounded in the job description and your existing CV evidence. TalentSphere estimate, not an employer ATS result.</p>
            <div className="ri-stack" style={{ marginTop: 14 }}>
              {suggestions.length === 0 && <p className="ri-small ri-muted">No suggestions available. Generate suggestions or apply a manual edit.</p>}
              {suggestions.map((sg) => (
                <div key={sg.id} className="ri-card-muted" style={{ padding: 14 }}>
                  <div className="ri-row-between" style={{ marginBottom: 8 }}>
                    <div>
                      <div style={{ fontWeight: 700, color: '#0B1C3A', fontSize: 14 }}>{sg.title || sg.section_title || 'Suggestion'}{sg.proposal_type ? ` · ${sg.proposal_type.replace(/_/g, ' ')}` : ''}</div>
                      <div className="ri-small ri-muted">{sg.why || sg.reason || sg.what || 'Review this suggested improvement.'}</div>
                    </div>
                    <span className={`ri-pill ${STATUS_PILL[sg.status] || 'ri-pill-orange'}`}>{(sg.status || 'PROPOSED').toLowerCase()}</span>
                  </div>
                  {(sg.what || sg.where || sg.improve || sg.correction) && (
                    <div className="ri-small ri-muted" style={{ lineHeight: 1.6, marginBottom: 10 }}>
                      {[sg.what, sg.where, sg.improve, sg.correction].filter(Boolean).map((line, i) => <div key={i}>{line}</div>)}
                    </div>
                  )}
                  {(sg.original_text || sg.proposed_text || sg.before_text || sg.after_text) && (
                    <div className="ri-grid ri-grid-2" style={{ marginTop: 10 }}>
                      <div><div className="ri-small ri-muted" style={{ marginBottom: 4 }}>Before</div><div className="ri-pre">{sg.original_text || sg.before_text || '—'}</div></div>
                      <div><div className="ri-small ri-muted" style={{ marginBottom: 4 }}>After</div><div className="ri-pre">{sg.proposed_text || sg.after_text || '—'}</div></div>
                    </div>
                  )}
                  {sg.placeholders?.length > 0 && <div className="ri-warn" style={{ marginTop: 10 }}>Verify these placeholders before accepting: {sg.placeholders.join(', ')}</div>}
                  <div className="ri-row" style={{ marginTop: 10 }}>
                    <button type="button" className="ri-btn ri-btn-teal ri-btn-sm" disabled={busy===`accept-${sg.id}` || sg.status==='ACCEPTED'} onClick={() => decide(sg.id, 'accept')}><Check size={14} />Accept</button>
                    <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" disabled={busy===`reject-${sg.id}` || sg.status==='REJECTED'} onClick={() => decide(sg.id, 'reject')}><X size={14} />Reject</button>
                    {sg.status !== 'PROPOSED' && <button type="button" className="ri-btn ri-btn-ghost ri-btn-sm" disabled={busy===`restore-${sg.id}`} onClick={() => decide(sg.id, 'restore')}>Reset</button>}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="ri-stack">
          <div className="ri-card">
            <h2 className="ri-card-title">Manual edit</h2>
            <p className="ri-card-sub">Apply your own grounded edit. This updates the working draft and can be recalculated.</p>
            <div className="ri-stack" style={{ marginTop: 14 }}>
              <div className="ri-field"><label>Section</label><select className="ri-select" value={manual.section} onChange={(e)=>setManual({...manual, section:e.target.value})}>{SECTIONS.map(x=><option key={x} value={x}>{x.replace(/_/g, ' ')}</option>)}</select></div>
              <div className="ri-field"><label>Instruction (optional)</label><input className="ri-input" value={manual.instruction} onChange={(e)=>setManual({...manual,instruction:e.target.value})} placeholder="What changed and why" /></div>
              <div className="ri-field"><label>Replacement text</label><textarea className="ri-textarea" style={{ minHeight: 160 }} value={manual.replacement} onChange={(e)=>setManual({...manual,replacement:e.target.value})} placeholder="Paste the improved text for this section..." /></div>
              <button type="button" className="ri-btn ri-btn-outline" onClick={applyManual} disabled={busy==='manual'}>{busy==='manual' ? 'Applying…' : 'Apply manual edit'}</button>
            </div>
          </div>

          <div className="ri-card">
            <h2 className="ri-card-title">Live preview (draft)</h2>
            <p className="ri-card-sub">Current working draft after accepted/manual changes.</p>
            <pre className="ri-pre" style={{ marginTop: 12, maxHeight: 420, whiteSpace: 'pre-wrap' }}>{workingText || 'No draft content yet.'}</pre>
          </div>
        </div>
      </div>
    </div>
  );
}
