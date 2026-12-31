import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Copy, Download, FileText, Plus, Save, Sparkles, Trash2, Wand2 } from 'lucide-react';
import { toast } from 'sonner';
import { resumeIntelligenceService } from '../../../services/resumeIntelligenceService';
import { RiError, RiSpinner, StatusPill, formatRiDate } from '../../../components/resume-intelligence/ui';
import '../../../styles/resume-intelligence.css';

const emptyDoc = () => ({
  name: 'New CV',
  template_key: 'traditional',
  document_status: 'draft',
  structured_content: {
    personal: { full_name: '', headline: '', email: '', phone: '', location: '', linkedin: '', website: '' },
    summary: '',
    skills: [],
    experience: [{ title: '', company: '', location: '', start_date: '', end_date: '', bullets: [''] }],
    education: [{ degree: '', institution: '', location: '', start_date: '', end_date: '', details: '' }],
    projects: [],
    certifications: [],
    languages: [],
  },
});

function linesToList(text) { return String(text || '').split('\n').map(s => s.trim()).filter(Boolean); }
function listToLines(arr) { return (arr || []).map((x) => (typeof x === 'string' ? x : (x?.name || x?.label || ''))).filter(Boolean).join('\n'); }

function asArray(v) { return Array.isArray(v) ? v : (v ? [v] : []); }
function bulletsToLines(bullets) { return asArray(bullets).map((b) => (typeof b === 'string' ? b : (b?.text || ''))).filter(Boolean); }
function linesToBullets(text) { return linesToList(text).map((textLine) => ({ text: textLine })); }
function splitDates(dates) {
  const raw = String(dates || '').trim();
  if (!raw) return { start_date: '', end_date: '' };
  const parts = raw.split(/\s*(?:-|–|—|to)\s*/i);
  if (parts.length === 1) return { start_date: parts[0].trim(), end_date: '' };
  return { start_date: (parts[0] || '').trim(), end_date: (parts.slice(1).join(' - ') || '').trim() };
}
function joinDates(start, end) {
  const s = String(start || '').trim();
  const e = String(end || '').trim();
  if (s && e) return `${s} - ${e}`;
  return s || e || '';
}

function backendToForm(content) {
  const base = emptyDoc().structured_content;
  if (!content || typeof content !== 'object') return base;
  // Already in simplified form
  if (content.personal || content.experience || content.education || typeof content.summary === 'string') {
    const sc = { ...base, ...content };
    sc.personal = { ...base.personal, ...(content.personal || {}) };
    sc.skills = Array.isArray(content.skills) ? content.skills.map(s => typeof s === 'string' ? s : (s?.name || s?.label || '')).filter(Boolean) : (typeof content.skills === 'string' ? linesToList(content.skills.replace(/,/g, '\n')) : []);
    sc.experience = asArray(content.experience).length ? asArray(content.experience).map((e) => ({ title:'', company:'', location:'', start_date:'', end_date:'', bullets:[''], ...e, bullets: Array.isArray(e?.bullets) ? e.bullets.map(b=>typeof b==='string'?b:(b?.text||'')).filter(Boolean) : linesToList(String(e?.bullets||'')) })) : base.experience;
    sc.education = asArray(content.education).length ? asArray(content.education).map((e) => ({ degree:'', institution:'', location:'', start_date:'', end_date:'', details:'', ...e })) : base.education;
    sc.projects = asArray(content.projects).map((p)=> typeof p==='string' ? {name:p, description:''} : ({name:p?.name||p?.title||'', description:p?.description||p?.text||''}));
    sc.certifications = asArray(content.certifications).map((c)=> typeof c==='string' ? c : (c?.name||c?.title||'')).filter(Boolean);
    sc.languages = asArray(content.languages).map((l)=> typeof l==='string' ? l : (l?.name||l?.language||'')).filter(Boolean);
    return sc;
  }

  const header = content.header || {};
  const links = asArray(header.links).map((l) => (typeof l === 'string' ? l : (l?.url || l?.label || ''))).filter(Boolean);
  const linkedin = links.find((l) => /linkedin/i.test(l)) || '';
  const website = links.find((l) => !/linkedin/i.test(l)) || '';
  const personal = {
    full_name: header.name || '',
    headline: header.professional_title || header.headline || '',
    email: header.email || '',
    phone: header.phone || '',
    location: header.location || '',
    linkedin,
    website,
  };

  const sections = asArray(content.sections);
  const findSections = (...types) => sections.filter((s) => types.includes(String(s?.type || '').toLowerCase()));
  const firstSection = (...types) => findSections(...types)[0];
  const summarySection = firstSection('summary', 'profile', 'objective');
  const summary = summarySection
    ? (summarySection.entries || []).map((e) => [e?.text, ...bulletsToLines(e?.bullets)].filter(Boolean).join('\n')).filter(Boolean).join('\n\n')
    : '';

  const skills = [];
  for (const sec of findSections('skills', 'technical_skills', 'soft_skills', 'languages')) {
    for (const entry of asArray(sec.entries)) {
      if (entry?.text) skills.push(...String(entry.text).split(/[,\n•]/).map((x)=>x.trim()).filter(Boolean));
      for (const b of bulletsToLines(entry?.bullets)) skills.push(...b.split(/[,\n•]/).map((x)=>x.trim()).filter(Boolean));
      if (entry?.heading && !entry?.text && !asArray(entry?.bullets).length) skills.push(entry.heading);
    }
  }
  const uniqSkills = [...new Set(skills.filter(Boolean))];

  const experience = [];
  for (const sec of findSections('experience', 'work_experience', 'employment', 'volunteer')) {
    for (const entry of asArray(sec.entries)) {
      const dates = splitDates(entry?.dates);
      experience.push({
        title: entry?.heading || '',
        company: entry?.subheading || '',
        location: entry?.location || '',
        start_date: dates.start_date,
        end_date: dates.end_date,
        bullets: bulletsToLines(entry?.bullets).length ? bulletsToLines(entry?.bullets) : (entry?.text ? linesToList(entry.text) : ['']),
      });
    }
  }

  const education = [];
  for (const sec of findSections('education', 'academic')) {
    for (const entry of asArray(sec.entries)) {
      const dates = splitDates(entry?.dates);
      education.push({
        degree: entry?.heading || '',
        institution: entry?.subheading || '',
        location: entry?.location || '',
        start_date: dates.start_date,
        end_date: dates.end_date,
        details: entry?.text || bulletsToLines(entry?.bullets).join(' '),
      });
    }
  }

  const projects = [];
  for (const sec of findSections('projects', 'project')) {
    for (const entry of asArray(sec.entries)) {
      projects.push({ name: entry?.heading || '', description: entry?.text || bulletsToLines(entry?.bullets).join(' ') || entry?.subheading || '' });
    }
  }

  const certifications = [];
  for (const sec of findSections('certifications', 'certification', 'licenses')) {
    for (const entry of asArray(sec.entries)) {
      const line = [entry?.heading, entry?.subheading, entry?.dates].filter(Boolean).join(' — ');
      if (line) certifications.push(line);
      for (const b of bulletsToLines(entry?.bullets)) certifications.push(b);
    }
  }

  const languages = [];
  for (const sec of findSections('languages')) {
    for (const entry of asArray(sec.entries)) {
      if (entry?.text) languages.push(...String(entry.text).split(/[,\n•]/).map((x)=>x.trim()).filter(Boolean));
      for (const b of bulletsToLines(entry?.bullets)) languages.push(b);
    }
  }

  return {
    ...base,
    personal,
    summary,
    skills: uniqSkills,
    experience: experience.length ? experience : base.experience,
    education: education.length ? education : base.education,
    projects,
    certifications,
    languages,
  };
}

function formToBackendContent(sc, existingContent) {
  const existing = (existingContent && typeof existingContent === 'object') ? existingContent : {};
  const header = {
    ...(existing.header || {}),
    name: sc.personal?.full_name || '',
    professional_title: sc.personal?.headline || '',
    email: sc.personal?.email || '',
    phone: sc.personal?.phone || '',
    location: sc.personal?.location || '',
    links: [sc.personal?.linkedin, sc.personal?.website].filter(Boolean),
  };

  const sections = [];
  if (String(sc.summary || '').trim()) {
    sections.push({ type: 'summary', title: 'Professional Summary', entries: [{ heading: '', subheading: '', dates: '', location: '', text: String(sc.summary || '').trim(), bullets: [] }] });
  }

  const skills = asArray(sc.skills).map((s)=>typeof s==='string'?s:(s?.name||'')).map((s)=>s.trim()).filter(Boolean);
  if (skills.length) {
    sections.push({ type: 'skills', title: 'Skills', entries: [{ heading: '', subheading: '', dates: '', location: '', text: skills.join(', '), bullets: [] }] });
  }

  const experienceEntries = asArray(sc.experience).map((e) => ({
    heading: e?.title || '',
    subheading: e?.company || '',
    dates: joinDates(e?.start_date, e?.end_date),
    location: e?.location || '',
    text: '',
    bullets: linesToBullets(asArray(e?.bullets).join('\n')),
  })).filter((e) => e.heading || e.subheading || e.text || e.bullets.length || e.dates);
  if (experienceEntries.length) sections.push({ type: 'experience', title: 'Work Experience', entries: experienceEntries });

  const educationEntries = asArray(sc.education).map((e) => ({
    heading: e?.degree || '',
    subheading: e?.institution || '',
    dates: joinDates(e?.start_date, e?.end_date),
    location: e?.location || '',
    text: e?.details || '',
    bullets: [],
  })).filter((e) => e.heading || e.subheading || e.text || e.dates);
  if (educationEntries.length) sections.push({ type: 'education', title: 'Education', entries: educationEntries });

  const projectEntries = asArray(sc.projects).map((p) => {
    const name = typeof p === 'string' ? p : (p?.name || '');
    const description = typeof p === 'string' ? '' : (p?.description || '');
    return { heading: name, subheading: '', dates: '', location: '', text: description, bullets: [] };
  }).filter((e)=>e.heading || e.text);
  if (projectEntries.length) sections.push({ type: 'projects', title: 'Projects', entries: projectEntries });

  const certEntries = asArray(sc.certifications).map((c) => {
    const name = typeof c === 'string' ? c : (c?.name || '');
    return { heading: name, subheading: '', dates: '', location: '', text: '', bullets: [] };
  }).filter((e)=>e.heading);
  if (certEntries.length) sections.push({ type: 'certifications', title: 'Certifications', entries: certEntries });

  const languageEntries = asArray(sc.languages).map((l)=>typeof l==='string'?l:(l?.name||'')).filter(Boolean);
  if (languageEntries.length) sections.push({ type: 'languages', title: 'Languages', entries: [{ heading: '', subheading:'', dates:'', location:'', text: languageEntries.join(', '), bullets: [] }] });

  // Preserve unknown sections from backend so edits don't drop data.
  const known = new Set(['summary','profile','objective','skills','technical_skills','soft_skills','experience','work_experience','employment','volunteer','education','academic','projects','project','certifications','certification','licenses','languages']);
  for (const sec of asArray(existing.sections)) {
    const t = String(sec?.type || '').toLowerCase();
    if (!known.has(t)) sections.push(sec);
  }

  return { ...existing, header, sections };
}

function normalizeDoc(doc) {
  const base = emptyDoc();
  const content = doc?.structured_content || doc?.content || {};
  const sc = backendToForm(content);
  return { ...base, ...doc, name: doc?.name || doc?.title || base.name, document_status: (doc?.document_status || doc?.status || base.document_status || 'draft').toLowerCase(), structured_content: sc, _raw_content: content };
}

export default function CvBuilderPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const isNew = !id || id === 'new';
  const [loading, setLoading] = useState(!isNew);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [doc, setDoc] = useState(emptyDoc());
  const [templates, setTemplates] = useState([]);
  const [versions, setVersions] = useState([]);
  const [ats, setAts] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [tailorJobId, setTailorJobId] = useState('');
  const [busy, setBusy] = useState('');

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [tplRes, jobsRes] = await Promise.all([
        resumeIntelligenceService.getTemplates().catch(() => ({ templates: [] })),
        resumeIntelligenceService.listJobs().catch(() => ({ jobs: [], snapshots: [] })),
      ]);
      setTemplates(tplRes?.templates || []);
      setJobs(jobsRes?.jobs || jobsRes?.snapshots || jobsRes?.items || []);
      if (!isNew) {
        const res = await resumeIntelligenceService.getDocument(id);
        setDoc(normalizeDoc(res?.document || res));
        const v = await resumeIntelligenceService.getVersions(id).catch(() => ({ versions: [] }));
        setVersions(v?.versions || v?.items || []);
      } else {
        setDoc(emptyDoc());
      }
    } catch (e) { setError(e); }
    finally { setLoading(false); }
  };

  useEffect(() => { load(); }, [id]); // eslint-disable-line

  const sc = doc.structured_content || emptyDoc().structured_content;
  const setSc = (patch) => setDoc((d) => ({ ...d, structured_content: { ...(d.structured_content || {}), ...patch } }));
  const setPersonal = (patch) => setSc({ personal: { ...(sc.personal || {}), ...patch } });

  const updateArrayItem = (key, index, patch) => {
    const arr = [...(sc[key] || [])];
    arr[index] = { ...(arr[index] || {}), ...patch };
    setSc({ [key]: arr });
  };
  const addArrayItem = (key, value) => setSc({ [key]: [...(sc[key] || []), value] });
  const removeArrayItem = (key, index) => setSc({ [key]: (sc[key] || []).filter((_, i) => i !== index) });

  const save = async () => {
    setSaving(true);
    try {
      const content = formToBackendContent(sc, doc?._raw_content || doc?.content || doc?.structured_content);
      const payload = {
        title: doc.name,
        template_key: doc.template_key,
        status: (doc.document_status || 'active').toUpperCase(),
        content,
        document_type: 'RESUME',
      };
      if (isNew) {
        const res = await resumeIntelligenceService.createDocument(payload);
        const created = res?.document || res;
        toast.success('CV saved.');
        navigate(`/career/resume-intelligence/cv/${created.id}`, { replace: true });
      } else {
        const res = await resumeIntelligenceService.updateDocument(id, payload);
        setDoc(normalizeDoc(res?.document || res));
        toast.success('CV saved.');
      }
    } catch (e) { toast.error(e.message || 'Could not save CV.'); }
    finally { setSaving(false); }
  };

  const runAts = async () => {
    if (isNew) { toast.error('Save the CV first.'); return; }
    setBusy('ats');
    try {
      const res = await resumeIntelligenceService.runAtsCheck(id);
      setAts(res?.ats || res?.ats_check || res);
      toast.success('ATS check completed.');
    } catch (e) { toast.error(e.message || 'ATS check failed.'); }
    finally { setBusy(''); }
  };

  const doExport = async (format) => {
    if (isNew) { toast.error('Save the CV first.'); return; }
    setBusy(`export-${format}`);
    try {
      await resumeIntelligenceService.exportDocument(id, format, 'download');
      toast.success(`${format.toUpperCase()} downloaded.`);
    } catch (e) { toast.error(e.message || `Could not export ${format.toUpperCase()}.`); }
    finally { setBusy(''); }
  };

  const tailor = async () => {
    if (isNew) { toast.error('Save the CV first.'); return; }
    if (!tailorJobId) { toast.error('Select a job description first.'); return; }
    setBusy('tailor');
    try {
      const res = await resumeIntelligenceService.tailorDocument(id, { job_snapshot_id: Number(tailorJobId), title: `${doc.name || 'CV'} — Tailored` });
      const created = res?.document || res;
      toast.success('Tailored CV created.');
      if (created?.id) navigate(`/career/resume-intelligence/cv/${created.id}`);
    } catch (e) { toast.error(e.message || 'Could not tailor CV.'); }
    finally { setBusy(''); }
  };

  const duplicate = async () => {
    if (isNew) return;
    setBusy('duplicate');
    try {
      const res = await resumeIntelligenceService.duplicateDocument(id, { title: `${doc.name || 'CV'} (copy)` });
      const created = res?.document || res;
      toast.success('CV duplicated.');
      if (created?.id) navigate(`/career/resume-intelligence/cv/${created.id}`);
    } catch (e) { toast.error(e.message || 'Could not duplicate CV.'); }
    finally { setBusy(''); }
  };

  const restoreVersion = async (versionId) => {
    setBusy(`restore-${versionId}`);
    try {
      const res = await resumeIntelligenceService.restoreVersion(id, versionId);
      setDoc(normalizeDoc(res?.document || res));
      toast.success('Version restored.');
      const v = await resumeIntelligenceService.getVersions(id).catch(() => ({ versions: [] }));
      setVersions(v?.versions || v?.items || []);
    } catch (e) { toast.error(e.message || 'Could not restore version.'); }
    finally { setBusy(''); }
  };

  const remove = async () => {
    if (isNew) return;
    if (!window.confirm('Delete this CV document?')) return;
    try {
      await resumeIntelligenceService.deleteDocument(id);
      toast.success('CV deleted.');
      navigate('/career/resume-intelligence');
    } catch (e) { toast.error(e.message || 'Could not delete CV.'); }
  };

  const skillsText = useMemo(() => (Array.isArray(sc.skills) ? sc.skills.map(s => typeof s === 'string' ? s : (s?.name || '')).filter(Boolean).join(', ') : ''), [sc.skills]);

  if (loading) return <div className="ri-page"><RiSpinner label="Loading CV builder…" /></div>;
  if (error) return <div className="ri-page"><RiError error={error} onRetry={load} /></div>;

  return (
    <div className="ri-page">
      <div className="ri-row-between" style={{ marginBottom: 16 }}>
        <div>
          <Link to="/career/resume-intelligence" className="ri-btn ri-btn-ghost ri-btn-sm" style={{ paddingLeft: 0 }}><ArrowLeft size={14} /> Resume Intelligence</Link>
          <p className="ri-kicker" style={{ color: '#1F9C86', marginTop: 8 }}>CV Builder</p>
          <h1 className="career-display" style={{ fontSize: 30, color: '#0B1C3A', margin: '4px 0 4px' }}>{isNew ? 'Create a CV' : (doc.name || 'CV document')}</h1>
          <p className="ri-small ri-muted">ATS-friendly, single-column, evidence-based. Never invent facts you cannot verify.</p>
        </div>
        <div className="ri-row">
          {!isNew && <StatusPill status={doc.document_status || 'draft'} />}
          <button type="button" className="ri-btn ri-btn-outline" onClick={save} disabled={saving}><Save size={15} />{saving ? 'Saving…' : 'Save'}</button>
          {!isNew && <button type="button" className="ri-btn ri-btn-primary" onClick={() => navigate(`/career/resume-intelligence/match/new?resume=${id}`)}><Wand2 size={15} />Match to job</button>}
        </div>
      </div>

      <div className="ri-two-col">
        <div className="ri-stack">
          <div className="ri-card">
            <h2 className="ri-card-title">Document setup</h2>
            <div className="ri-grid ri-grid-2" style={{ marginTop: 14 }}>
              <div className="ri-field"><label>CV name</label><input className="ri-input" value={doc.name || ''} onChange={(e) => setDoc({ ...doc, name: e.target.value })} placeholder="e.g. Backend Engineer CV" /></div>
              <div className="ri-field">
                <label>Template</label>
                <select className="ri-select" value={doc.template_key || 'ats_safe'} onChange={(e) => setDoc({ ...doc, template_key: e.target.value })}>
                  {(templates.length ? templates : [{ template_key: 'ats_safe', label: 'Traditional' }, { template_key: 'modern_professional', label: 'Modern' }, { template_key: 'technical', label: 'Technical' }, { template_key: 'graduate', label: 'Entry-level' }, { template_key: 'executive', label: 'Experienced' }]).map((t) => (
                    <option key={t.template_key || t.key} value={t.template_key || t.key}>{t.label || t.template_key || t.key}</option>
                  ))}
                </select>
              </div>
            </div>
            <p className="ri-help" style={{ marginTop: 10 }}>All templates are ATS-friendly: single column, standard headings, no tables or graphics.</p>
          </div>

          <div className="ri-card">
            <h2 className="ri-card-title">Personal details</h2>
            <div className="ri-grid ri-grid-2" style={{ marginTop: 14 }}>
              {[['full_name','Full name'],['headline','Professional headline'],['email','Email'],['phone','Phone'],['location','Location'],['linkedin','LinkedIn'],['website','Website / portfolio']].map(([k,label]) => (
                <div className="ri-field" key={k}><label>{label}</label><input className="ri-input" value={sc.personal?.[k] || ''} onChange={(e) => setPersonal({ [k]: e.target.value })} /></div>
              ))}
            </div>
          </div>

          <div className="ri-card">
            <h2 className="ri-card-title">Professional summary</h2>
            <div className="ri-field" style={{ marginTop: 12 }}>
              <label>Summary</label>
              <textarea className="ri-textarea" value={sc.summary || ''} onChange={(e) => setSc({ summary: e.target.value })} placeholder="A short, factual summary of your value and focus..." />
            </div>
          </div>

          <div className="ri-card">
            <h2 className="ri-card-title">Skills</h2>
            <div className="ri-field" style={{ marginTop: 12 }}>
              <label>Skills (comma or line separated)</label>
              <textarea className="ri-textarea" style={{ minHeight: 90 }} value={skillsText} onChange={(e) => setSc({ skills: e.target.value.split(/[\n,]/).map(s=>s.trim()).filter(Boolean) })} placeholder="Python, Flask, PostgreSQL, Docker..." />
            </div>
          </div>

          <div className="ri-card">
            <div className="ri-row-between">
              <h2 className="ri-card-title">Experience</h2>
              <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={() => addArrayItem('experience', { title:'', company:'', location:'', start_date:'', end_date:'', bullets:[''] })}><Plus size={14} />Add role</button>
            </div>
            <div className="ri-stack" style={{ marginTop: 14 }}>
              {(sc.experience || []).map((item, idx) => (
                <div key={idx} className="ri-card-muted">
                  <div className="ri-row-between" style={{ marginBottom: 10 }}>
                    <strong style={{ color: '#0B1C3A' }}>Role {idx + 1}</strong>
                    {(sc.experience || []).length > 1 && <button type="button" className="ri-btn ri-btn-ghost ri-btn-sm" onClick={() => removeArrayItem('experience', idx)}><Trash2 size={14} /></button>}
                  </div>
                  <div className="ri-grid ri-grid-2">
                    <div className="ri-field"><label>Job title</label><input className="ri-input" value={item.title || ''} onChange={(e) => updateArrayItem('experience', idx, { title: e.target.value })} /></div>
                    <div className="ri-field"><label>Company</label><input className="ri-input" value={item.company || ''} onChange={(e) => updateArrayItem('experience', idx, { company: e.target.value })} /></div>
                    <div className="ri-field"><label>Location</label><input className="ri-input" value={item.location || ''} onChange={(e) => updateArrayItem('experience', idx, { location: e.target.value })} /></div>
                    <div className="ri-grid ri-grid-2">
                      <div className="ri-field"><label>Start</label><input className="ri-input" value={item.start_date || ''} onChange={(e) => updateArrayItem('experience', idx, { start_date: e.target.value })} placeholder="2022" /></div>
                      <div className="ri-field"><label>End</label><input className="ri-input" value={item.end_date || ''} onChange={(e) => updateArrayItem('experience', idx, { end_date: e.target.value })} placeholder="Present" /></div>
                    </div>
                  </div>
                  <div className="ri-field" style={{ marginTop: 10 }}>
                    <label>Bullets (one per line)</label>
                    <textarea className="ri-textarea" style={{ minHeight: 100 }} value={(item.bullets || []).join('\n')} onChange={(e) => updateArrayItem('experience', idx, { bullets: linesToList(e.target.value) })} placeholder="Built ...&#10;Improved ..." />
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="ri-card">
            <div className="ri-row-between">
              <h2 className="ri-card-title">Education</h2>
              <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={() => addArrayItem('education', { degree:'', institution:'', location:'', start_date:'', end_date:'', details:'' })}><Plus size={14} />Add education</button>
            </div>
            <div className="ri-stack" style={{ marginTop: 14 }}>
              {(sc.education || []).map((item, idx) => (
                <div key={idx} className="ri-card-muted">
                  <div className="ri-row-between" style={{ marginBottom: 10 }}>
                    <strong style={{ color: '#0B1C3A' }}>Education {idx + 1}</strong>
                    {(sc.education || []).length > 1 && <button type="button" className="ri-btn ri-btn-ghost ri-btn-sm" onClick={() => removeArrayItem('education', idx)}><Trash2 size={14} /></button>}
                  </div>
                  <div className="ri-grid ri-grid-2">
                    <div className="ri-field"><label>Degree / qualification</label><input className="ri-input" value={item.degree || ''} onChange={(e) => updateArrayItem('education', idx, { degree: e.target.value })} /></div>
                    <div className="ri-field"><label>Institution</label><input className="ri-input" value={item.institution || ''} onChange={(e) => updateArrayItem('education', idx, { institution: e.target.value })} /></div>
                    <div className="ri-field"><label>Start</label><input className="ri-input" value={item.start_date || ''} onChange={(e) => updateArrayItem('education', idx, { start_date: e.target.value })} /></div>
                    <div className="ri-field"><label>End</label><input className="ri-input" value={item.end_date || ''} onChange={(e) => updateArrayItem('education', idx, { end_date: e.target.value })} /></div>
                  </div>
                  <div className="ri-field" style={{ marginTop: 10 }}><label>Details (optional)</label><input className="ri-input" value={item.details || ''} onChange={(e) => updateArrayItem('education', idx, { details: e.target.value })} /></div>
                </div>
              ))}
            </div>
          </div>

          <div className="ri-card">
            <div className="ri-row-between">
              <h2 className="ri-card-title">Projects & certifications (optional)</h2>
            </div>
            <div className="ri-field" style={{ marginTop: 12 }}>
              <label>Projects (one per line: Name - description)</label>
              <textarea className="ri-textarea" value={(sc.projects || []).map(p => typeof p === 'string' ? p : `${p?.name || ''}${p?.description ? ` - ${p.description}` : ''}`).join('\n')} onChange={(e) => setSc({ projects: linesToList(e.target.value).map(line => { const [name,...rest]=line.split(' - '); return { name: name?.trim()||line, description: rest.join(' - ').trim() }; }) })} />
            </div>
            <div className="ri-field" style={{ marginTop: 12 }}>
              <label>Certifications (one per line)</label>
              <textarea className="ri-textarea" style={{ minHeight: 90 }} value={(sc.certifications || []).map(c => typeof c === 'string' ? c : (c?.name || '')).filter(Boolean).join('\n')} onChange={(e) => setSc({ certifications: linesToList(e.target.value) })} />
            </div>
          </div>
        </div>

        <div className="ri-stack">
          <div className="ri-card ri-sticky">
            <h2 className="ri-card-title">Preview & actions</h2>
            <p className="ri-card-sub">Use this to sanity-check structure before exporting or matching.</p>
            <div className="ri-doc-preview" style={{ marginTop: 14 }}>
              <h1>{sc.personal?.full_name || doc.name || 'Your Name'}</h1>
              <p className="ri-muted">{[sc.personal?.headline, sc.personal?.location].filter(Boolean).join(' · ') || 'Professional headline'}</p>
              <p className="ri-small ri-muted">{[sc.personal?.email, sc.personal?.phone, sc.personal?.linkedin, sc.personal?.website].filter(Boolean).join(' · ')}</p>
              {sc.summary && <><h2>Summary</h2><p>{sc.summary}</p></>}
              {(sc.skills || []).length > 0 && <><h2>Skills</h2><p>{(sc.skills || []).map(s => typeof s === 'string' ? s : s?.name).filter(Boolean).join(' · ')}</p></>}
              {(sc.experience || []).some(e => e.title || e.company || (e.bullets||[]).length) && <><h2>Experience</h2>{(sc.experience || []).map((e, i) => (
                <div key={i} style={{ marginBottom: 12 }}>
                  <h3>{e.title || 'Role'}{e.company ? ` — ${e.company}` : ''}</h3>
                  <p className="ri-small ri-muted">{[e.location, [e.start_date, e.end_date].filter(Boolean).join(' - ')].filter(Boolean).join(' · ')}</p>
                  {(e.bullets || []).filter(Boolean).length > 0 && <ul>{(e.bullets || []).filter(Boolean).map((b, j) => <li key={j}>{b}</li>)}</ul>}
                </div>
              ))}</>}
              {(sc.education || []).some(e => e.degree || e.institution) && <><h2>Education</h2>{(sc.education || []).map((e, i) => (
                <div key={i} style={{ marginBottom: 10 }}>
                  <h3>{e.degree || 'Qualification'}</h3>
                  <p className="ri-small ri-muted">{[e.institution, [e.start_date, e.end_date].filter(Boolean).join(' - ')].filter(Boolean).join(' · ')}</p>
                  {e.details && <p>{e.details}</p>}
                </div>
              ))}</>}
            </div>

            <div className="ri-divider" />
            <div className="ri-row" style={{ flexWrap: 'wrap' }}>
              <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={runAts} disabled={busy==='ats' || isNew}><CheckCircle2 size={14} />{busy==='ats' ? 'Checking…' : 'ATS check'}</button>
              <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={() => doExport('pdf')} disabled={!!busy || isNew}><Download size={14} />PDF</button>
              <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={() => doExport('docx')} disabled={!!busy || isNew}><Download size={14} />DOCX</button>
              <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={duplicate} disabled={!!busy || isNew}><Copy size={14} />Duplicate</button>
              {!isNew && <button type="button" className="ri-btn ri-btn-danger ri-btn-sm" onClick={remove}><Trash2 size={14} />Delete</button>}
            </div>

            <div className="ri-divider" />
            <div className="ri-field">
              <label>Tailor to a job</label>
              <div className="ri-row">
                <select className="ri-select" value={tailorJobId} onChange={(e) => setTailorJobId(e.target.value)}>
                  <option value="">Select saved job…</option>
                  {jobs.map((j) => <option key={j.id} value={j.id}>{j.title || 'Untitled role'}{(j.company || j.company_name) ? ` — ${j.company || j.company_name}` : ''}</option>)}
                </select>
                <button type="button" className="ri-btn ri-btn-teal ri-btn-sm" onClick={tailor} disabled={busy==='tailor' || isNew}>Tailor</button>
              </div>
            </div>
          </div>

          {ats && (
            <div className="ri-card">
              <h2 className="ri-card-title">ATS check</h2>
              <p className="ri-card-sub">Structural/readability checks for ATS-friendly formatting. This is not an employer ATS score.</p>
              <div style={{ marginTop: 12 }}>
                <span className={`ri-pill ${(ats.score || 0) >= 80 ? 'ri-pill-green' : (ats.score || 0) >= 60 ? 'ri-pill-orange' : 'ri-pill-red'}`}>ATS readiness {Math.round(ats.score || 0)} / 100</span>
              </div>
              <div className="ri-stack" style={{ marginTop: 12 }}>
                {(ats.checks || ats.items || []).map((check, i) => (
                  <div key={i} className="ri-check-item">
                    <span className={`ri-check-icon ${check.status === 'pass' ? 'pass' : (check.status === 'warn' ? 'warn' : (check.status === 'info' ? 'pass' : 'fail'))}`}>{check.status === 'pass' || check.status === 'info' ? '✓' : '!'}</span>
                    <div>
                      <div style={{ fontWeight: 600, color: '#0B1C3A' }}>{check.label || check.name}</div>
                      <div className="ri-small ri-muted">{check.message || check.detail}</div>
                    </div>
                  </div>
                ))}
                {!(ats.checks || ats.items || []).length && <p className="ri-small ri-muted">No check details returned.</p>}
              </div>
            </div>
          )}

          {!isNew && versions.length > 0 && (
            <div className="ri-card">
              <h2 className="ri-card-title">Versions</h2>
              <div className="ri-stack" style={{ marginTop: 12 }}>
                {versions.slice(0, 8).map((v) => (
                  <div key={v.id} className="ri-row-between" style={{ borderBottom: '1px solid #EFEDEA', paddingBottom: 10 }}>
                    <div>
                      <div style={{ fontWeight: 600, color: '#0B1C3A', fontSize: 13 }}>{v.change_note || v.label || `Version ${v.version_number || v.id}`}</div>
                      <div className="ri-small ri-muted">{formatRiDate(v.created_at)} · {v.change_source || v.source || 'snapshot'}</div>
                    </div>
                    <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={() => restoreVersion(v.version_number || v.id)} disabled={busy===`restore-${v.version_number || v.id}`}>Restore</button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
