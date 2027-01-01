import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight, BarChart3, FilePlus2, FileText, Layers3, Mail, ScanSearch, Sparkles, Upload, Wand2,
} from 'lucide-react';
import { toast } from 'sonner';
import { resumeIntelligenceService } from '../../../services/resumeIntelligenceService';
import { RiEmpty, RiError, RiSpinner, StatusPill, formatRiDate } from '../../../components/resume-intelligence/ui';
import '../../../styles/resume-intelligence.css';

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'documents', label: 'CVs & documents' },
  { id: 'jobs', label: 'Job descriptions' },
  { id: 'matches', label: 'Match reports' },
  { id: 'letters', label: 'Cover letters' },
];

export default function ResumeIntelligenceWorkspace() {
  const navigate = useNavigate();
  const [tab, setTab] = useState('overview');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [workspace, setWorkspace] = useState(null);
  const [usage, setUsage] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [creatingJob, setCreatingJob] = useState(false);
  const [jobForm, setJobForm] = useState({ title: '', company_name: '', location: '', source_type: 'pasted', raw_text: '', source_url: '' });
  const [importingPassport, setImportingPassport] = useState(false);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [ws, us] = await Promise.all([resumeIntelligenceService.getWorkspace(), resumeIntelligenceService.getUsage()]);
      const w = ws?.workspace || ws || {};
      // normalize backend /workspace/summary shape
      setWorkspace({
        ...w,
        documents: w.documents || w.recent_documents || [],
        jobs: w.jobs || w.recent_jobs || [],
        matches: w.matches || w.recent_reports || [],
        cover_letters: w.cover_letters || (w.recent_documents || []).filter((d) => d.document_type === 'COVER_LETTER'),
        optimizations: w.optimizations || w.recent_sessions || [],
        counts: w.counts || {},
      });
      setUsage(us?.usage ? us : (us || null));
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const stats = useMemo(() => {
    const w = workspace || {};
    const counts = w.counts || {};
    return [
      { label: 'CVs & versions', value: counts.resumes ?? (w.documents || []).filter((d) => d.document_type !== 'COVER_LETTER').length, note: 'Original, optimized, tailored', icon: FileText },
      { label: 'Match reports', value: counts.match_reports ?? (w.matches || []).length, note: 'Explainable ATS-style scores', icon: BarChart3 },
      { label: 'Optimizations', value: counts.optimization_sessions ?? (w.optimizations || []).length, note: 'Reviewable suggestion sessions', icon: Wand2 },
      { label: 'Cover letters', value: counts.cover_letters ?? (w.cover_letters || []).length, note: 'Grounded, editable drafts', icon: Mail },
    ];
  }, [workspace]);

  const onUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const result = await resumeIntelligenceService.uploadResume(file, { preview: false, save: true });
      toast.success('CV uploaded and parsed.');
      const doc = result?.document || result?.resume_document;
      await load();
      if (doc?.id) navigate(`/career/resume-intelligence/cv/${doc.id}`);
    } catch (err) {
      toast.error(err.message || 'Upload failed.');
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  const onCreateJob = async (e) => {
    e.preventDefault();
    if (!jobForm.raw_text.trim() && !jobForm.source_url.trim()) {
      toast.error('Paste a job description or provide a job URL.');
      return;
    }
    setCreatingJob(true);
    try {
      const payload = {
        title: jobForm.title,
        company: jobForm.company_name,
        location: jobForm.location,
        raw_text: jobForm.raw_text,
        source_url: jobForm.source_url,
        url: jobForm.source_url,
        source_type: jobForm.source_url && !jobForm.raw_text ? 'URL' : 'PASTED',
      };
      const res = await resumeIntelligenceService.createJobSnapshot(payload);
      toast.success(res?.requires_review ? 'Job description saved. Review extracted text before matching.' : 'Job description saved.');
      setJobForm({ title: '', company_name: '', location: '', source_type: 'pasted', raw_text: '', source_url: '' });
      await load();
      const job = res?.snapshot || res?.job || res?.job_snapshot;
      if (job?.id) setTab('jobs');
    } catch (err) {
      toast.error(err.message || 'Could not save job description.');
    } finally {
      setCreatingJob(false);
    }
  };

  const onImportPassport = async () => {
    setImportingPassport(true);
    try {
      const res = await resumeIntelligenceService.importTalentPassport();
      toast.success('Talent Passport imported as a CV draft.');
      await load();
      const doc = res?.document;
      if (doc?.id) navigate(`/career/resume-intelligence/cv/${doc.id}`);
    } catch (err) {
      toast.error(err.message || 'Could not import Talent Passport.');
    } finally {
      setImportingPassport(false);
    }
  };

  const createBlank = async () => {
    try {
      const res = await resumeIntelligenceService.createDocument({
        title: 'New CV draft',
        template_key: 'ats_safe',
        status: 'ACTIVE',
        source: 'BLANK',
        document_type: 'RESUME',
      });
      const doc = res?.document;
      toast.success('CV draft created.');
      if (doc?.id) navigate(`/career/resume-intelligence/cv/${doc.id}`);
    } catch (err) {
      toast.error(err.message || 'Could not create CV.');
    }
  };

  const quickMatch = async () => {
    const doc = (workspace?.documents || []).find((d) => d.document_type !== 'COVER_LETTER') || (workspace?.documents || [])[0];
    const job = (workspace?.jobs || [])[0];
    if (!doc || !job) {
      toast.error('Add a CV and a job description first.');
      return;
    }
    try {
      const res = await resumeIntelligenceService.createMatch({ document_id: doc.id, job_snapshot_id: job.id });
      toast.success('Match report ready.');
      const match = res?.report || res?.match || res?.match_report;
      if (match?.id) navigate(`/career/resume-intelligence/match/${match.id}`);
      else load();
    } catch (err) {
      toast.error(err.message || 'Could not run match.');
    }
  };

  return (
    <div className="ri-page">
      <div className="ri-hero">
        <p className="ri-kicker">TalentSphere Resume Intelligence</p>
        <h1>Make every application clearer, stronger, and more relevant.</h1>
        <p>
          Upload a CV, analyze a job description, get an explainable ATS-style match report, and turn the right
          suggestions into an optimized CV and cover letter. All grounded in your real TalentSphere profile.
        </p>
        <div className="ri-row" style={{ marginTop: 18 }}>
          <label className="ri-btn ri-btn-teal" style={{ cursor: uploading ? 'wait' : 'pointer' }}>
            <Upload size={15} /> {uploading ? 'Uploading…' : 'Upload CV'}
            <input type="file" accept=".pdf,.docx,.txt" style={{ display: 'none' }} onChange={onUpload} disabled={uploading} />
          </label>
          <button type="button" className="ri-btn ri-btn-outline" style={{ background: 'rgba(255,255,255,.08)', color: '#fff', borderColor: 'rgba(255,255,255,.22)' }} onClick={createBlank}>
            <FilePlus2 size={15} /> Build from scratch
          </button>
          <button type="button" className="ri-btn ri-btn-outline" style={{ background: 'rgba(255,255,255,.08)', color: '#fff', borderColor: 'rgba(255,255,255,.22)' }} onClick={onImportPassport} disabled={importingPassport}>
            <Sparkles size={15} /> {importingPassport ? 'Importing…' : 'Use Talent Passport'}
          </button>
          <button type="button" className="ri-btn ri-btn-outline" style={{ background: 'rgba(255,255,255,.08)', color: '#fff', borderColor: 'rgba(255,255,255,.22)' }} onClick={quickMatch}>
            <ScanSearch size={15} /> Quick match
          </button>
        </div>
        <p className="ri-small" style={{ color: '#9FB2CC', marginTop: 14 }}>
          Scores are TalentSphere estimates based on visible content. They do not guarantee employer ATS outcomes.
        </p>
      </div>

      {loading && <RiSpinner label="Loading Resume Intelligence workspace…" />}
      {error && <div style={{ marginTop: 16 }}><RiError error={error} onRetry={load} /></div>}

      {!loading && !error && (
        <>
          <div className="ri-grid ri-grid-4" style={{ marginTop: 18 }}>
            {stats.map((s) => {
              const Icon = s.icon;
              return (
                <div key={s.label} className="ri-stat">
                  <div className="ri-row-between">
                    <div>
                      <div className="ri-stat-label">{s.label}</div>
                      <div className="ri-stat-value">{s.value}</div>
                      <div className="ri-stat-note">{s.note}</div>
                    </div>
                    <Icon size={18} color="#3ECFB2" />
                  </div>
                </div>
              );
            })}
          </div>

          {usage && (
            <div className="ri-card" style={{ marginTop: 16 }}>
              <div className="ri-row-between">
                <div>
                  <h2 className="ri-card-title">Usage & plan</h2>
                  <p className="ri-card-sub">Deterministic checks and edits are free. AI actions use your monthly Resume Intelligence allowance.</p>
                </div>
                <span className={`ri-pill ${usage.unlimited || usage.paid ? 'ri-pill-teal' : 'ri-pill-navy'}`}>{usage.unlimited || usage.paid ? 'Paid plan active' : 'Free plan'}</span>
              </div>
              <div className="ri-grid ri-grid-3" style={{ marginTop: 14 }}>
                {Object.entries(usage.usage || {}).map(([key, value]) => (
                  <div key={key} className="ri-card-muted" style={{ padding: 14 }}>
                    <div className="ri-stat-label">{key.replace(/_/g, ' ')}</div>
                    <div style={{ fontSize: 18, fontWeight: 700, color: '#0B1C3A', marginTop: 4 }}>
                      {value.unlimited ? 'Unlimited' : `${value.remaining} remaining`}
                    </div>
                    {!value.unlimited && <div className="ri-small ri-muted">{value.used} used / {value.limit} monthly</div>}
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="ri-card" style={{ marginTop: 16 }}>
            <div className="ri-tabs">
              {TABS.map((t) => (
                <button key={t.id} type="button" className={`ri-tab ${tab === t.id ? 'is-active' : ''}`} onClick={() => setTab(t.id)}>{t.label}</button>
              ))}
            </div>

            {tab === 'overview' && (
              <div className="ri-grid ri-grid-2">
                <div>
                  <p className="ri-section-title">Recent match reports</p>
                  {(workspace?.matches || []).length === 0 ? <RiEmpty title="No match reports yet" description="Upload a CV and add a job description to generate your first explainable match report." /> : (
                    <div className="ri-stack">
                      {(workspace.matches || []).slice(0, 4).map((m) => (
                        <Link key={m.id} to={`/career/resume-intelligence/match/${m.id}`} className="ri-card-muted" style={{ textDecoration: 'none', display: 'block' }}>
                          <div className="ri-row-between">
                            <div>
                              <div style={{ fontWeight: 700, color: '#0B1C3A' }}>{m.job_title || m.job?.title || 'Job match'}</div>
                              <div className="ri-small ri-muted">{m.company_name || m.job_company || m.job?.company || 'Company not specified'} · {formatRiDate(m.created_at)}</div>
                            </div>
                            <div className="ri-row"><span className="ri-pill ri-pill-teal">{Math.round(m.overall_score ?? m.score?.overall ?? 0)} / 100</span><ArrowRight size={15} color="#5D6B7E" /></div>
                          </div>
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
                <div>
                  <p className="ri-section-title">Quick start</p>
                  <div className="ri-stack">
                    <div className="ri-card-muted">
                      <div className="ri-row" style={{ marginBottom: 8 }}><ScanSearch size={16} color="#1F9C86" /><strong style={{ color: '#0B1C3A' }}>Match a CV to a job</strong></div>
                      <p className="ri-small ri-muted">Get a transparent score, missing keywords, and evidence-based suggestions.</p>
                    </div>
                    <div className="ri-card-muted">
                      <div className="ri-row" style={{ marginBottom: 8 }}><Wand2 size={16} color="#1F9C86" /><strong style={{ color: '#0B1C3A' }}>Optimize safely</strong></div>
                      <p className="ri-small ri-muted">Review every suggestion. Nothing is fabricated and originals are never overwritten silently.</p>
                    </div>
                    <div className="ri-card-muted">
                      <div className="ri-row" style={{ marginBottom: 8 }}><Mail size={16} color="#1F9C86" /><strong style={{ color: '#0B1C3A' }}>Generate a cover letter</strong></div>
                      <p className="ri-small ri-muted">Use verified CV facts and the target role to draft a specific, professional letter.</p>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {tab === 'documents' && (
              <div>
                <div className="ri-row-between" style={{ marginBottom: 14 }}>
                  <div>
                    <h3 className="ri-card-title">Your CVs & documents</h3>
                    <p className="ri-card-sub">Originals, optimized versions, tailored copies, and builder drafts.</p>
                  </div>
                  <div className="ri-row">
                    <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={createBlank}><FilePlus2 size={14} />New CV</button>
                    <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={onImportPassport} disabled={importingPassport}><Sparkles size={14} />Import Passport</button>
                  </div>
                </div>
                {(workspace?.documents || []).length === 0 ? (
                  <RiEmpty title="No CV documents yet" description="Upload a CV, create one from scratch, or import your Talent Passport." />
                ) : (
                  <div style={{ overflowX: 'auto' }}>
                    <table className="ri-table">
                      <thead><tr><th>Name</th><th>Status</th><th>Template</th><th>Updated</th><th></th></tr></thead>
                      <tbody>
                        {(workspace.documents || []).map((doc) => (
                          <tr key={doc.id}>
                            <td><div style={{ fontWeight: 600, color: '#0B1C3A' }}>{doc.title || doc.name || 'Untitled CV'}</div><div className="ri-small ri-muted">{doc.source_type || 'document'}</div></td>
                            <td><StatusPill status={doc.document_status || doc.status || 'draft'} /></td>
                            <td>{doc.template_key || 'traditional'}</td>
                            <td>{formatRiDate(doc.updated_at)}</td>
                            <td><Link className="ri-btn ri-btn-outline ri-btn-sm" to={`/career/resume-intelligence/cv/${doc.id}`}>Open</Link></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            {tab === 'jobs' && (
              <div className="ri-grid ri-grid-2">
                <div>
                  <p className="ri-section-title">Saved job descriptions</p>
                  {(workspace?.jobs || []).length === 0 ? <RiEmpty title="No job descriptions yet" description="Paste a job description or save one from a URL/TalentSphere opportunity." /> : (
                    <div className="ri-stack">
                      {(workspace.jobs || []).map((job) => (
                        <div key={job.id} className="ri-card-muted">
                          <div className="ri-row-between">
                            <div>
                              <div style={{ fontWeight: 700, color: '#0B1C3A' }}>{job.title || 'Untitled role'}</div>
                              <div className="ri-small ri-muted">{job.company || job.company_name || 'Company not specified'} · {job.source_type || 'source'}</div>
                            </div>
                            <StatusPill status={job.requires_review ? 'review' : 'ready'} />
                          </div>
                          <div className="ri-small ri-muted" style={{ marginTop: 8 }}>{formatRiDate(job.created_at)}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
                <div>
                  <p className="ri-section-title">Add a job description</p>
                  <form className="ri-stack" onSubmit={onCreateJob}>
                    <div className="ri-field"><label>Job title</label><input className="ri-input" value={jobForm.title} onChange={(e) => setJobForm({ ...jobForm, title: e.target.value })} placeholder="e.g. Backend Engineer" /></div>
                    <div className="ri-grid ri-grid-2">
                      <div className="ri-field"><label>Company</label><input className="ri-input" value={jobForm.company_name} onChange={(e) => setJobForm({ ...jobForm, company_name: e.target.value })} placeholder="Company name" /></div>
                      <div className="ri-field"><label>Location</label><input className="ri-input" value={jobForm.location} onChange={(e) => setJobForm({ ...jobForm, location: e.target.value })} placeholder="Kigali / Remote" /></div>
                    </div>
                    <div className="ri-field"><label>Source URL (optional)</label><input className="ri-input" value={jobForm.source_url} onChange={(e) => setJobForm({ ...jobForm, source_url: e.target.value })} placeholder="https://..." /></div>
                    <div className="ri-field"><label>Job description</label><textarea className="ri-textarea" style={{ minHeight: 180 }} value={jobForm.raw_text} onChange={(e) => setJobForm({ ...jobForm, raw_text: e.target.value })} placeholder="Paste the job description here..." /></div>
                    <div className="ri-row">
                      <button type="submit" className="ri-btn ri-btn-primary" disabled={creatingJob}>{creatingJob ? 'Saving…' : 'Save job description'}</button>
                      <span className="ri-small ri-muted">External URLs are fetched safely and shown for review.</span>
                    </div>
                  </form>
                </div>
              </div>
            )}

            {tab === 'matches' && (
              <div>
                <p className="ri-section-title">Match reports</p>
                {(workspace?.matches || []).length === 0 ? <RiEmpty title="No match reports yet" description="Run a match from a CV and a job description." action={<button type="button" className="ri-btn ri-btn-primary ri-btn-sm" onClick={quickMatch}><ScanSearch size={14} />Run quick match</button>} /> : (
                  <div className="ri-stack">
                    {(workspace.matches || []).map((m) => (
                      <div key={m.id} className="ri-card-muted">
                        <div className="ri-row-between">
                          <div className="ri-row" style={{ alignItems: 'flex-start' }}>
                            <div className="ri-score-ring" style={{ width: 64, height: 64, borderWidth: 5 }}><strong style={{ fontSize: 20 }}>{Math.round(m.overall_score ?? m.score?.overall ?? 0)}</strong><span>score</span></div>
                            <div>
                              <div style={{ fontWeight: 700, color: '#0B1C3A' }}>{m.job_title || m.job?.title || 'Match report'}</div>
                              <div className="ri-small ri-muted">{m.company_name || m.job_company || m.job?.company || 'Company not specified'} · {formatRiDate(m.created_at)}</div>
                              <div className="ri-small ri-muted" style={{ marginTop: 4 }}>Resume: {m.document_title || m.resume_name || m.resume_document_name || 'CV'}</div>
                            </div>
                          </div>
                          <div className="ri-row">
                            <Link className="ri-btn ri-btn-outline ri-btn-sm" to={`/career/resume-intelligence/match/${m.id}`}>Open report</Link>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {tab === 'letters' && (
              <div>
                <div className="ri-row-between" style={{ marginBottom: 14 }}>
                  <div>
                    <h3 className="ri-card-title">Cover letters</h3>
                    <p className="ri-card-sub">Grounded drafts tied to your CV and target role.</p>
                  </div>
                  <Link className="ri-btn ri-btn-outline ri-btn-sm" to="/career/resume-intelligence/cover-letter/new"><Mail size={14} />New cover letter</Link>
                </div>
                {(workspace?.cover_letters || []).length === 0 ? <RiEmpty title="No cover letters yet" description="Generate a cover letter from a saved job and CV." action={<Link className="ri-btn ri-btn-primary ri-btn-sm" to="/career/resume-intelligence/cover-letter/new">Create cover letter</Link>} /> : (
                  <div className="ri-stack">
                    {(workspace.cover_letters || []).map((l) => (
                      <div key={l.id} className="ri-card-muted">
                        <div className="ri-row-between">
                          <div>
                            <div style={{ fontWeight: 700, color: '#0B1C3A' }}>{l.title || l.name || l.role_title || 'Cover letter'}</div>
                            <div className="ri-small ri-muted">{l.company_name || 'Company not specified'} · {formatRiDate(l.updated_at || l.created_at)}</div>
                          </div>
                          <div className="ri-row"><StatusPill status={l.status || 'draft'} /><Link className="ri-btn ri-btn-outline ri-btn-sm" to={`/career/resume-intelligence/cover-letter/${l.id}`}>Open</Link></div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
