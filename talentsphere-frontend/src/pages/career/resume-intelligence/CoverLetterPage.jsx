import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Download, Save, Sparkles, Wand2 } from 'lucide-react';
import { toast } from 'sonner';
import { resumeIntelligenceService } from '../../../services/resumeIntelligenceService';
import { RiError, RiSpinner, StatusPill, formatRiDate } from '../../../components/resume-intelligence/ui';
import '../../../styles/resume-intelligence.css';

const TONE_OPTIONS = [
  { value: 'professional', label: 'Professional' },
  { value: 'formal', label: 'Formal' },
  { value: 'warm', label: 'Warm' },
  { value: 'confident', label: 'Confident' },
  { value: 'direct', label: 'Direct' },
  { value: 'enthusiastic', label: 'Enthusiastic' },
];

function paragraphsFromContent(content) {
  if (!content || typeof content !== 'object') return '';
  const paragraphs = content.body?.paragraphs;
  if (Array.isArray(paragraphs) && paragraphs.length) {
    return paragraphs.map((p) => (typeof p === 'string' ? p : p?.text || '')).filter(Boolean).join('\n\n');
  }
  return String(content.body?.text || content.plain_text || '').trim();
}

const ACTIONS = [
  { value: 'rewrite', label: 'Rewrite' },
  { value: 'shorter', label: 'Make shorter' },
  { value: 'persuasive', label: 'More persuasive' },
  { value: 'professional', label: 'More professional' },
  { value: 'tone', label: 'Change tone' },
  { value: 'opening', label: 'Improve opening' },
  { value: 'personalize', label: 'Personalize' },
];

export default function CoverLetterPage() {
  const { id } = useParams();
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const isNew = !id || id === 'new';
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState(null);
  const [letter, setLetter] = useState(null);
  const [docs, setDocs] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [versions, setVersions] = useState([]);
  const [form, setForm] = useState({
    resume_document_id: search.get('resume') || '',
    job_snapshot_id: search.get('job') || '',
    match_report_id: search.get('match') || '',
    tone: 'professional',
    company_name: '',
    role_title: '',
    hiring_manager_name: '',
    motivation: '',
  });
  const [draft, setDraft] = useState({ name: '', content: '' });
  const [action, setAction] = useState('rewrite');
  const [tone, setTone] = useState('professional');
  const [opportunityNote, setOpportunityNote] = useState(null);

  // Deep link from an opportunity page: ?opportunity=job&opportunity_ref=123
  const oppKind = search.get('opportunity');
  const oppRef = search.get('opportunity_ref') || search.get('ref');

  const load = async () => {
    setLoading(true); setError(null);
    try {
      const [d, j] = await Promise.all([
        resumeIntelligenceService.listDocuments({ document_type: 'RESUME' }).catch(() => ({ documents: [] })),
        resumeIntelligenceService.listJobs().catch(() => ({ snapshots: [], jobs: [] })),
      ]);
      setDocs((d?.documents || d?.items || []).filter(x=>x.document_type!=='COVER_LETTER'));
      setJobs(j?.jobs || j?.snapshots || j?.items || []);
      if (!isNew) {
        const res = await resumeIntelligenceService.getCoverLetter(id);
        const l = res?.document || res?.cover_letter || res?.letter || res;
        setLetter(l);
        setDraft({ name: l?.title || l?.name || '', content: paragraphsFromContent(l?.content) });
        const v = await resumeIntelligenceService.getCoverLetterVersions(id).catch(() => ({ versions: [] }));
        setVersions(v?.versions || v?.items || []);
      }
    } catch (e) { setError(e); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [id]); // eslint-disable-line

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
          setForm((f) => ({
            ...f,
            job_snapshot_id: f.job_snapshot_id || String(s.id),
            company_name: f.company_name || s.company || s.company_name || '',
            role_title: f.role_title || s.title || '',
          }));
          setOpportunityNote(s);
        }
      } catch { /* non-fatal: the user can pick a job manually */ }
    })();
    return () => { active = false; };
  }, [isNew, oppRef, oppKind]);

  const create = async (e) => {
    e?.preventDefault();
    if (!form.job_snapshot_id && !form.role_title) { toast.error('Select a job or provide a role title.'); return; }
    setBusy('create');
    try {
      const payload = {
        resume_document_id: form.resume_document_id ? Number(form.resume_document_id) : undefined,
        job_snapshot_id: form.job_snapshot_id ? Number(form.job_snapshot_id) : undefined,
        tone: form.tone,
        company: form.company_name,
        role: form.role_title,
        hiring_manager: form.hiring_manager_name,
        motivation: form.motivation,
      };
      Object.keys(payload).forEach((k) => { if (payload[k] === '' || payload[k] == null) delete payload[k]; });
      const res = await resumeIntelligenceService.createCoverLetter(payload);
      const l = res?.document || res?.cover_letter || res?.letter || res;
      toast.success('Cover letter created.');
      if (l?.id) navigate(`/career/resume-intelligence/cover-letter/${l.id}`, { replace: true });
    } catch (e) { toast.error(e.message || 'Could not create cover letter.'); }
    finally { setBusy(''); }
  };

  const save = async () => {
    setBusy('save');
    try {
      const current = (letter?.content && typeof letter.content === 'object') ? letter.content : {};
      const content = {
        ...current,
        body: {
          ...(current.body || {}),
          paragraphs: draft.content.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean).map((text) => ({ text })),
        },
      };
      const res = await resumeIntelligenceService.updateCoverLetter(id, { title: draft.name, content, note: 'Manual edit' });
      const l = res?.document || res?.cover_letter || res?.letter || res;
      setLetter(l);
      setDraft((d) => ({ ...d, content: paragraphsFromContent(l?.content) }));
      toast.success('Cover letter saved as a new version.');
    } catch (e) { toast.error(e.message || 'Could not save.'); }
    finally { setBusy(''); }
  };

  const runAction = async () => {
    setBusy('action');
    try {
      const res = await resumeIntelligenceService.rewriteCoverLetter(id, { action, tone, apply: true });
      const l = res?.document || res?.cover_letter || res?.letter;
      if (l) { setLetter(l); setDraft({ name: l.title || l.name || '', content: paragraphsFromContent(l?.content) || draft.content }); }
      else { await load(); }
      toast.success(res?.summary || res?.message || 'Cover letter updated.');
    } catch (e) { toast.error(e.message || 'Could not update cover letter.'); }
    finally { setBusy(''); }
  };

  const exportLetter = async (format) => {
    setBusy(`export-${format}`);
    try { await resumeIntelligenceService.exportCoverLetter(id, format); toast.success(`${format.toUpperCase()} downloaded.`); }
    catch (e) { toast.error(e.message || 'Export failed.'); }
    finally { setBusy(''); }
  };

  const restore = async (versionId) => {
    setBusy(`restore-${versionId}`);
    try {
      const res = await resumeIntelligenceService.restoreCoverLetterVersion(id, versionId);
      const l = res?.document || res?.cover_letter || res?.letter || res;
      setLetter(l);
      setDraft({ name: l?.title || l?.name || '', content: paragraphsFromContent(l?.content) });
      toast.success('Version restored.');
    } catch (e) { toast.error(e.message || 'Could not restore version.'); }
    finally { setBusy(''); }
  };

  if (loading) return <div className="ri-page"><RiSpinner label="Loading cover letter…" /></div>;
  if (error) return <div className="ri-page"><RiError error={error} onRetry={load} /></div>;

  if (isNew) {
    return (
      <div className="ri-page">
        <Link to="/career/resume-intelligence" className="ri-btn ri-btn-ghost ri-btn-sm" style={{ paddingLeft: 0 }}><ArrowLeft size={14} /> Resume Intelligence</Link>
        <div className="ri-hero" style={{ marginTop: 10 }}>
          <p className="ri-kicker">Cover letter generator</p>
          <h1>Write a cover letter that sounds like you.</h1>
          <p>Generated from your real CV/profile and the target role. Specific, grounded, and easy to edit. No invented achievements.</p>
        </div>
        <div className="ri-card" style={{ marginTop: 16, maxWidth: 900 }}>
          {opportunityNote && (
            <div className="ri-info" style={{ marginBottom: 12 }}>
              Linked to your TalentSphere opportunity: <strong>{opportunityNote.title || opportunityNote.opportunity_title || `#${oppRef}`}</strong>
              {opportunityNote.company ? ` at ${opportunityNote.company}` : ''}. Role and company were prefilled from the listing — edit if needed.
            </div>
          )}
          <form className="ri-stack" onSubmit={create}>
            <div className="ri-grid ri-grid-2">
              <div className="ri-field"><label>CV (recommended)</label><select className="ri-select" value={form.resume_document_id} onChange={(e)=>setForm({...form,resume_document_id:e.target.value})}><option value="">Select a CV…</option>{docs.map(d=><option key={d.id} value={d.id}>{d.title || d.name || `CV #${d.id}`}</option>)}</select></div>
              <div className="ri-field"><label>Saved job description</label><select className="ri-select" value={form.job_snapshot_id} onChange={(e)=>setForm({...form,job_snapshot_id:e.target.value})}><option value="">Select a job…</option>{jobs.map(j=><option key={j.id} value={j.id}>{j.title || 'Untitled role'}{(j.company_name || j.company) ? ` — ${j.company_name || j.company}`:''}</option>)}</select></div>
              <div className="ri-field"><label>Role title (optional)</label><input className="ri-input" value={form.role_title} onChange={(e)=>setForm({...form,role_title:e.target.value})} placeholder="Backend Engineer" /></div>
              <div className="ri-field"><label>Company (optional)</label><input className="ri-input" value={form.company_name} onChange={(e)=>setForm({...form,company_name:e.target.value})} placeholder="Company name" /></div>
              <div className="ri-field"><label>Hiring manager (optional)</label><input className="ri-input" value={form.hiring_manager_name} onChange={(e)=>setForm({...form,hiring_manager_name:e.target.value})} placeholder="Hiring Manager" /></div>
              <div className="ri-field"><label>Tone</label><select className="ri-select" value={form.tone} onChange={(e)=>setForm({...form,tone:e.target.value})}>{TONE_OPTIONS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select></div>
            </div>
            <div className="ri-field"><label>Motivation / notes (optional)</label><textarea className="ri-textarea" value={form.motivation} onChange={(e)=>setForm({...form,motivation:e.target.value})} placeholder="Why this role/company? Any real context to include..." /></div>
            <div className="ri-info">The generator uses verified facts from your CV/Talent Passport and the selected job. Missing facts should be reviewed, not guessed.</div>
            <div className="ri-row"><button type="submit" className="ri-btn ri-btn-primary" disabled={busy==='create'}><Sparkles size={15} />{busy==='create'?'Generating…':'Generate cover letter'}</button></div>
          </form>
        </div>
      </div>
    );
  }

  const l = letter || {};
  return (
    <div className="ri-page">
      <div className="ri-row-between" style={{ marginBottom: 16 }}>
        <div>
          <Link to="/career/resume-intelligence" className="ri-btn ri-btn-ghost ri-btn-sm" style={{ paddingLeft: 0 }}><ArrowLeft size={14} /> Resume Intelligence</Link>
          <p className="ri-kicker" style={{ color: '#1F9C86', marginTop: 8 }}>Cover letter</p>
          <h1 className="career-display" style={{ fontSize: 30, color: '#0B1C3A', margin: '4px 0 4px' }}>{l.title || l.name || l.role_title || 'Cover letter'}</h1>
          <p className="ri-small ri-muted">{l.company_name || 'Company not specified'} · {formatRiDate(l.updated_at || l.created_at)}</p>
        </div>
        <div className="ri-row">
          <StatusPill status={l.status || 'draft'} />
          <button type="button" className="ri-btn ri-btn-outline" onClick={() => exportLetter('pdf')} disabled={!!busy}><Download size={15} />PDF</button>
          <button type="button" className="ri-btn ri-btn-outline" onClick={() => exportLetter('docx')} disabled={!!busy}><Download size={15} />DOCX</button>
          <button type="button" className="ri-btn ri-btn-primary" onClick={save} disabled={busy==='save'}><Save size={15} />{busy==='save'?'Saving…':'Save'}</button>
        </div>
      </div>

      <div className="ri-two-col">
        <div className="ri-card">
          <div className="ri-field">
            <label>Document name</label>
            <input className="ri-input" value={draft.name} onChange={(e)=>setDraft({...draft,name:e.target.value})} />
          </div>
          <div className="ri-field" style={{ marginTop: 14 }}>
            <label>Cover letter content</label>
            <textarea className="ri-textarea" style={{ minHeight: 520, fontFamily: 'Inter, sans-serif' }} value={draft.content} onChange={(e)=>setDraft({...draft,content:e.target.value})} />
          </div>
        </div>

        <div className="ri-stack">
          <div className="ri-card">
            <h2 className="ri-card-title">Improve with AI / rules</h2>
            <p className="ri-card-sub">Use grounded rewrites. The letter should stay factual and specific.</p>
            <div className="ri-field" style={{ marginTop: 14 }}>
              <label>Action</label>
              <select className="ri-select" value={action} onChange={(e)=>setAction(e.target.value)}>{ACTIONS.map(a=><option key={a.value} value={a.value}>{a.label}</option>)}</select>
            </div>
            {action === 'tone' && <div className="ri-field" style={{ marginTop: 10 }}><label>Tone</label><select className="ri-select" value={tone} onChange={(e)=>setTone(e.target.value)}>{TONE_OPTIONS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select></div>}
            <button type="button" className="ri-btn ri-btn-teal" style={{ marginTop: 14 }} onClick={runAction} disabled={busy==='action'}><Wand2 size={15} />{busy==='action' ? 'Applying…' : 'Apply action'}</button>
          </div>

          {versions.length > 0 && (
            <div className="ri-card">
              <h2 className="ri-card-title">Versions</h2>
              <div className="ri-stack" style={{ marginTop: 12 }}>
                {versions.slice(0, 8).map((v) => (
                  <div key={v.version_number || v.id} className="ri-row-between" style={{ borderBottom:'1px solid #EFEDEA', paddingBottom:10 }}>
                    <div>
                      <div style={{ fontWeight: 600, color: '#0B1C3A', fontSize: 13 }}>{v.label || `Version ${v.version_number || v.id}`}</div>
                      <div className="ri-small ri-muted">{formatRiDate(v.created_at)} · {v.change_summary || v.source || 'saved'}</div>
                    </div>
                    <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={() => restore(v.version_number || v.id)} disabled={busy===`restore-${v.version_number || v.id}`}>Restore</button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="ri-card">
            <h2 className="ri-card-title">Grounding</h2>
            <p className="ri-small ri-muted" style={{ lineHeight: 1.7 }}>
              This letter should only reference facts present in your CV, Talent Passport, job description, and notes you provided. If something is missing, edit it in rather than letting the system invent it.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
