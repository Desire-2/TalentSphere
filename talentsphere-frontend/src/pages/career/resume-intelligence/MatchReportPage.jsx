import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Mail, ScanSearch, Wand2, XCircle } from 'lucide-react';
import { toast } from 'sonner';
import { resumeIntelligenceService } from '../../../services/resumeIntelligenceService';
import {
  RiBar, RiEmpty, RiError, RiScoreRing, RiSpinner, formatRiDate, toneForScore,
} from '../../../components/resume-intelligence/ui';
import '../../../styles/resume-intelligence.css';

const CATEGORY_ORDER = [
  ['hard_skills', 'Hard skills'],
  ['experience', 'Experience & impact'],
  ['title', 'Title alignment'],
  ['education', 'Education'],
  ['soft_skills', 'Soft skills / competencies'],
  ['keywords', 'Other keywords'],
];
const DEFAULT_WEIGHTS = { hard_skills: 35, experience: 20, title: 15, education: 10, soft_skills: 10, keywords: 10 };

function normalizeMatchResponse(res) {
  const rr = res?.report || res?.match || res;
  if (!rr) return null;
  const full = rr.report && typeof rr.report === 'object' ? rr.report : {};
  return {
    ...full,
    ...rr,
    report: full,
    overall_score: rr.overall_score ?? full.score?.overall ?? 0,
    band_label: rr.band_label || full.score?.band_label || (rr.band ? String(rr.band).replace(/_/g, ' ') : ''),
    job_title: rr.job_title ?? full.job_requirements?.title,
    company_name: rr.job_company ?? rr.company_name,
    resume_name: rr.document_title,
    matched_keywords: full.keywords?.matched || rr.matched_keywords || [],
    missing_keywords: full.keywords?.missing || rr.missing_keywords || [],
    weak_keywords: full.keywords?.partial || rr.weak_keywords || [],
    category_scores: full.categories || rr.category_scores || {},
    suggestions: full.recommendations || rr.recommendations || [],
    disclaimer: rr.disclaimer || full.disclaimer,
  };
}

export default function MatchReportPage() {
  const { id } = useParams();
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const isNew = !id || id === 'new';
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState(null);
  const [report, setReport] = useState(null);
  const [docs, setDocs] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [showWeights, setShowWeights] = useState(false);
  const [weights, setWeights] = useState(DEFAULT_WEIGHTS);
  const [form, setForm] = useState({
    resume_document_id: search.get('resume') || '',
    job_snapshot_id: search.get('job') || '',
  });
  const [opportunityNote, setOpportunityNote] = useState(null);

  // Deep link from an opportunity page: ?opportunity=job&opportunity_ref=123&title=...
  // Creates (or reuses) the job snapshot for that opportunity and preselects it.
  const oppKind = search.get('opportunity');
  const oppRef = search.get('opportunity_ref') || search.get('ref');

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [docsRes, jobsRes] = await Promise.all([
        resumeIntelligenceService.listDocuments({ document_type: 'RESUME' }).catch(() => ({ documents: [] })),
        resumeIntelligenceService.listJobs().catch(() => ({ snapshots: [], jobs: [] })),
      ]);
      setDocs((docsRes?.documents || docsRes?.items || []).filter((d) => d.document_type !== 'COVER_LETTER'));
      setJobs(jobsRes?.jobs || jobsRes?.snapshots || jobsRes?.items || []);
      if (!isNew) {
        const res = await resumeIntelligenceService.getMatch(id);
        setReport(normalizeMatchResponse(res));
      } else {
        setReport(null);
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
          setForm((f) => (f.job_snapshot_id ? f : { ...f, job_snapshot_id: String(s.id) }));
          setOpportunityNote(s);
        }
      } catch { /* non-fatal: the user can pick a job manually */ }
    })();
    return () => { active = false; };
  }, [isNew, oppRef, oppKind]);

  const run = async (e) => {
    e?.preventDefault();
    if (!form.resume_document_id || !form.job_snapshot_id) {
      toast.error('Select a CV and a job description.');
      return;
    }
    setRunning(true);
    try {
      const payload = { document_id: Number(form.resume_document_id), job_snapshot_id: Number(form.job_snapshot_id), weights };
      const res = await resumeIntelligenceService.createMatch(payload);
      const m = normalizeMatchResponse(res);
      toast.success('Match report ready.');
      if (m?.id) navigate(`/career/resume-intelligence/match/${m.id}`, { replace: true });
      else setReport(m);
    } catch (err) { toast.error(err.message || 'Could not run match.'); }
    finally { setRunning(false); }
  };

  if (loading) return <div className="ri-page"><RiSpinner label="Loading match report…" /></div>;
  if (error) return <div className="ri-page"><RiError error={error} onRetry={load} /></div>;

  if (isNew) {
    return (
      <div className="ri-page">
        <Link to="/career/resume-intelligence" className="ri-btn ri-btn-ghost ri-btn-sm" style={{ paddingLeft: 0 }}><ArrowLeft size={14} /> Resume Intelligence</Link>
        <div className="ri-hero" style={{ marginTop: 10 }}>
          <p className="ri-kicker">ATS-style match report</p>
          <h1>See how your CV matches a real job.</h1>
          <p>Get a transparent, configurable 0–100 score, exact/semantic keyword evidence, missing skills, and practical next steps. This is a TalentSphere estimate, not an employer ATS decision.</p>
        </div>
        <div className="ri-card" style={{ marginTop: 16, maxWidth: 860 }}>
          <h2 className="ri-card-title">Run a match</h2>
          <p className="ri-card-sub">Pick the CV and job description to compare.</p>
          {opportunityNote && (
            <div className="ri-info" style={{ marginTop: 12 }}>
              Linked to your TalentSphere opportunity: <strong>{opportunityNote.title || opportunityNote.opportunity_title || `#${oppRef}`}</strong>
              {opportunityNote.company ? ` at ${opportunityNote.company}` : ''}. The job description was saved from the listing.
            </div>
          )}
          <form className="ri-stack" style={{ marginTop: 16 }} onSubmit={run}>
            <div className="ri-field">
              <label>CV document</label>
              <select className="ri-select" value={form.resume_document_id} onChange={(e) => setForm({ ...form, resume_document_id: e.target.value })}>
                <option value="">Select a CV…</option>
                {docs.map((d) => <option key={d.id} value={d.id}>{d.title || d.name || `CV #${d.id}`} ({d.status || d.document_status || 'active'})</option>)}
              </select>
            </div>
            <div className="ri-field">
              <label>Saved job description</label>
              <select className="ri-select" value={form.job_snapshot_id} onChange={(e) => setForm({ ...form, job_snapshot_id: e.target.value })}>
                <option value="">Select a saved job…</option>
                {jobs.map((j) => <option key={j.id} value={j.id}>{j.title || 'Untitled role'}{(j.company || j.company_name) ? ` — ${j.company || j.company_name}` : ''}{j.requires_review ? ' (needs review)' : ''}</option>)}
              </select>
            </div>
            <div>
              <button type="button" className="ri-btn ri-btn-ghost ri-btn-sm" style={{ paddingLeft: 0 }} onClick={() => setShowWeights(!showWeights)}>
                {showWeights ? 'Hide' : 'Customize'} scoring weights (default 35 / 20 / 15 / 10 / 10 / 10)
              </button>
              {showWeights && (
                <div className="ri-grid ri-grid-3" style={{ marginTop: 12 }}>
                  {CATEGORY_ORDER.map(([key, label]) => (
                    <div className="ri-field" key={key}>
                      <label>{label} (0–100)</label>
                      <input className="ri-input" type="number" min="0" max="100" value={weights[key]} onChange={(e) => setWeights({ ...weights, [key]: Number(e.target.value) })} />
                    </div>
                  ))}
                  <p className="ri-small ri-muted">Weights are normalized to 100 automatically. Inapplicable categories are redistributed proportionally and shown in the breakdown.</p>
                </div>
              )}
            </div>
            <div className="ri-info">Tip: save a new job description (pasted, uploaded, URL, or TalentSphere opportunity) from the Resume Intelligence workspace or the Career Agent.</div>
            <div className="ri-row">
              <button type="submit" className="ri-btn ri-btn-primary" disabled={running}><ScanSearch size={15} />{running ? 'Analyzing…' : 'Run match report'}</button>
              <Link to="/career/resume-intelligence" className="ri-btn ri-btn-outline">Cancel</Link>
            </div>
          </form>
          {docs.length === 0 && <div style={{ marginTop: 16 }}><RiEmpty title="No CV found" description="Upload or create a CV first." action={<Link className="ri-btn ri-btn-primary ri-btn-sm" to="/career/resume-intelligence/cv/new">Create CV</Link>} /></div>}
        </div>
      </div>
    );
  }

  const r = report || {};
  const score = r.overall_score ?? r?.report?.score?.overall ?? 0;
  const cats = r.category_scores || {};
  const matched = r.matched_keywords || [];
  const missing = r.missing_keywords || [];
  const weak = r.weak_keywords || [];
  const suggestions = r.suggestions || [];
  const calculation = r.report?.calculation || {};
  const ats = r.report?.ats || null;
  const disclaimer = r.disclaimer || 'TalentSphere estimate, not an employer ATS score.';

  return (
    <div className="ri-page">
      <div className="ri-row-between" style={{ marginBottom: 16 }}>
        <div>
          <Link to="/career/resume-intelligence" className="ri-btn ri-btn-ghost ri-btn-sm" style={{ paddingLeft: 0 }}><ArrowLeft size={14} /> Resume Intelligence</Link>
          <p className="ri-kicker" style={{ color: '#1F9C86', marginTop: 8 }}>Match report</p>
          <h1 className="career-display" style={{ fontSize: 30, color: '#0B1C3A', margin: '4px 0 4px' }}>{r.job_title || 'Job match'}</h1>
          <p className="ri-small ri-muted">{r.company_name || 'Company not specified'} · {formatRiDate(r.created_at)} · CV: {r.resume_name || 'Document'} · Engine {r.engine_version || 'ts-rie-1.0'}</p>
        </div>
        <div className="ri-row">
          <button type="button" className="ri-btn ri-btn-teal" onClick={() => navigate(`/career/resume-intelligence/optimize/new?resume=${r.document_id || ''}&job=${r.job_snapshot_id || ''}&match=${r.id || ''}`)}><Wand2 size={15} />Optimize CV</button>
          <Link className="ri-btn ri-btn-outline" to={`/career/resume-intelligence/cover-letter/new?resume=${r.document_id || ''}&job=${r.job_snapshot_id || ''}&match=${r.id || ''}`}><Mail size={15} />Cover letter</Link>
        </div>
      </div>

      <div className="ri-grid ri-grid-3">
        <div className="ri-card">
          <div className="ri-row" style={{ gap: 18 }}>
            <RiScoreRing score={score} />
            <div>
              <div style={{ fontWeight: 800, color: '#0B1C3A', fontSize: 20 }}>{Math.round(score)} / 100</div>
              <div className="ri-small ri-muted">TalentSphere match score</div>
              <div style={{ marginTop: 8 }}><span className={`ri-pill ${score >= 75 ? 'ri-pill-green' : score >= 50 ? 'ri-pill-orange' : 'ri-pill-red'}`}>{r.band_label || (score >= 75 ? 'Strong match' : score >= 50 ? 'Fair match' : 'Needs work')}</span></div>
            </div>
          </div>
          <div className="ri-divider" />
          <p className="ri-small ri-muted" style={{ lineHeight: 1.7 }}>
            Transparent weighted estimate based on visible CV evidence. <strong>Not</strong> an employer's ATS score.
          </p>
          {ats && <div className="ri-small ri-muted" style={{ marginTop: 8 }}>ATS readability: <strong>{Math.round(ats.score || 0)} / 100</strong> ({ats.passed || 0} passed, {ats.warnings || 0} warnings, {ats.failures || 0} issues)</div>}
          <div className="ri-warn" style={{ marginTop: 12 }}>{disclaimer}</div>
        </div>

        <div className="ri-card" style={{ gridColumn: 'span 2' }}>
          <h2 className="ri-card-title">Category breakdown</h2>
          <p className="ri-card-sub">Each category is scored 0–100; its weight determines how many points it contributes to the total. {calculation.formula || ''}</p>
          <div className="ri-stack" style={{ marginTop: 14 }}>
            {CATEGORY_ORDER.map(([key, label]) => {
              const item = cats[key] || {};
              const value = Number(item.score ?? 0);
              const weight = Number(item.effective_weight ?? item.weight ?? 0);
              const points = Number(item.weighted_points ?? 0);
              return (
                <div key={key}>
                  <div className="ri-row-between" style={{ marginBottom: 6 }}>
                    <span style={{ fontSize: 13, fontWeight: 600, color: '#0B1C3A' }}>{item.label || label}</span>
                    <span className="ri-small ri-muted">{Math.round(value)} / 100 · weight {Math.round(weight)} · {points.toFixed(1)} pts</span>
                  </div>
                  <RiBar value={value} tone={item.applicable === false ? undefined : toneForScore(value)} />
                  {(item.summary || item.status === 'not_applicable') && <div className="ri-small ri-muted" style={{ marginTop: 5 }}>{item.summary || 'Not applicable; weight redistributed.'}</div>}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {calculation.notes?.length > 0 && (
        <div className="ri-card" style={{ marginTop: 16 }}>
          <h2 className="ri-card-title">How this score was calculated</h2>
          <ul className="ri-small ri-muted" style={{ margin: '10px 0 0 18px', lineHeight: 1.7 }}>
            {calculation.notes.map((note, i) => <li key={i}>{note}</li>)}
            {calculation.keyword_formula && <li>{calculation.keyword_formula}</li>}
            {calculation.title_formula && <li>{calculation.title_formula}</li>}
          </ul>
        </div>
      )}

      <div className="ri-grid ri-grid-2" style={{ marginTop: 16 }}>
        <div className="ri-card">
          <h2 className="ri-card-title">Matched evidence</h2>
          <p className="ri-card-sub">Keywords and signals found in your CV, with match method.</p>
          <div className="ri-stack" style={{ marginTop: 14 }}>
            {matched.length === 0 && <p className="ri-small ri-muted">No matched keywords recorded.</p>}
            {matched.slice(0, 30).map((k, i) => (
              <div key={i} className="ri-row" style={{ justifyContent: 'space-between', borderBottom: '1px solid #EFEDEA', paddingBottom: 8 }}>
                <div className="ri-row"><CheckCircle2 size={14} color="#1F9C86" /><span style={{ fontSize: 13, color: '#0B1C3A' }}>{k.keyword || k.term || k.name}{k.matched_term && k.matched_term !== k.keyword ? ` ↔ ${k.matched_term}` : ''}</span></div>
                <span className="ri-pill ri-pill-teal">{String(k.method || k.match_type || k.type || 'match').replace(/_/g, ' ')}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="ri-card">
          <h2 className="ri-card-title">Missing / weak evidence</h2>
          <p className="ri-card-sub">Important job signals not clearly visible in the CV.</p>
          <div className="ri-stack" style={{ marginTop: 14 }}>
            {[...missing.map((m) => ({ ...(typeof m === 'string' ? { keyword: m } : m), _kind: 'missing' })),
              ...weak.map((m) => ({ ...(typeof m === 'string' ? { keyword: m } : m), _kind: 'weak' }))].slice(0, 30).map((k, i) => (
              <div key={i} className="ri-row" style={{ justifyContent: 'space-between', borderBottom: '1px solid #EFEDEA', paddingBottom: 8 }}>
                <div className="ri-row"><XCircle size={14} color={k._kind === 'weak' ? '#F07C2E' : '#D9534F'} /><span style={{ fontSize: 13, color: '#0B1C3A' }}>{k.keyword || k.term || k.name || String(k)}</span></div>
                <span className={`ri-pill ${k._kind === 'weak' ? 'ri-pill-orange' : 'ri-pill-red'}`}>{k._kind}</span>
              </div>
            ))}
            {missing.length === 0 && weak.length === 0 && <p className="ri-small ri-muted">No missing/weak keywords recorded.</p>}
          </div>
        </div>
      </div>

      <div className="ri-card" style={{ marginTop: 16 }}>
        <div className="ri-row-between">
          <div>
            <h2 className="ri-card-title">Recommendations</h2>
            <p className="ri-card-sub">Five-part, evidence-based explanations you can review. No fabricated experience is added automatically.</p>
          </div>
          <button type="button" className="ri-btn ri-btn-primary ri-btn-sm" onClick={() => navigate(`/career/resume-intelligence/optimize/new?resume=${r.document_id || ''}&job=${r.job_snapshot_id || ''}&match=${r.id || ''}`)}><Wand2 size={14} />Open optimization studio</button>
        </div>
        <div className="ri-stack" style={{ marginTop: 14 }}>
          {suggestions.length === 0 && <p className="ri-small ri-muted">No suggestions were returned. You can still open the optimization studio for manual edits.</p>}
          {suggestions.map((s, i) => (
            <div key={s.id || i} className="ri-card-muted" style={{ padding: 14 }}>
              <div className="ri-row-between">
                <div style={{ fontWeight: 700, color: '#0B1C3A', fontSize: 14 }}>
                  {typeof s === 'string' ? s : (s.what || s.title || s.action || s.keyword || 'Recommendation')}
                </div>
                {typeof s === 'object' && (s.severity || s.priority) && (
                  <span className={`ri-pill ${['high', 'critical', 'error'].includes(s.severity || s.priority) ? 'ri-pill-red' : ['medium', 'warning'].includes(s.severity || s.priority) ? 'ri-pill-orange' : 'ri-pill-teal'}`}>{s.severity || s.priority}</span>
                )}
              </div>
              {typeof s === 'object' && (
                <div className="ri-small ri-muted" style={{ marginTop: 8, lineHeight: 1.7 }}>
                  {s.why && <div><strong>Why:</strong> {s.why}</div>}
                  {s.where && <div><strong>Where:</strong> {s.where}</div>}
                  {s.improve && <div><strong>How to improve:</strong> {s.improve}</div>}
                  {s.correction && <div><strong>Guardrail:</strong> {s.correction}</div>}
                  {s.reason && !s.why && <div>{s.reason}</div>}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
