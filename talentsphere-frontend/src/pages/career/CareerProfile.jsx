import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertCircle, ArrowUpRight, FileText, Loader2, Save, Upload, X, Plus, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { careerApi } from '../../services/career';
import api from '../../services/api';
import { ErrorState, Spinner } from '../../components/career/ui';

const EMPTY = {
  first_name: '',
  last_name: '',
  location: '',
  professional_title: '',
  professional_summary: '',
  desired_position: '',
  years_of_experience: 0,
  education_level: '',
  skills: '',
  preferred_location: '',
  work_authorization: '',
  desired_salary_min: '',
  salary_currency: 'USD',
  linkedin_url: '',
  github_url: '',
  portfolio_url: '',
};

function parseSkills(value) {
  if (Array.isArray(value)) return value.join(', ');
  if (!value) return '';
  try {
    const parsed = JSON.parse(value);
    return Array.isArray(parsed) ? parsed.join(', ') : String(value);
  } catch {
    return String(value);
  }
}

const CV_MAX_SIZE = 10 * 1024 * 1024;
const CV_ACCEPTED_EXTENSIONS = ['.pdf', '.docx', '.png', '.jpg', '.jpeg', '.tif', '.tiff', '.webp', '.bmp'];
const CV_ACCEPT_ATTR = CV_ACCEPTED_EXTENSIONS.join(',');

function formatFileSize(bytes = 0) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 KB';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10 * 1024 ? 1 : 0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function getFileExtension(name = '') {
  const dot = String(name).lastIndexOf('.');
  return dot >= 0 ? String(name).slice(dot).toLowerCase() : '';
}

function formatCvValue(value) {
  if (value === null || value === undefined || value === '') return '—';
  if (Array.isArray(value)) {
    const values = value.filter((item) => item !== null && item !== undefined && item !== '');
    return values.length ? values.map((item) => formatCvValue(item)).join(', ') : '—';
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value).filter(([, item]) => (
      item !== null && item !== undefined && item !== ''
      && !(Array.isArray(item) && item.length === 0)
    ));
    return entries.length
      ? entries.map(([key, item]) => `${key.replace(/_/g, ' ')}: ${formatCvValue(item)}`).join(' · ')
      : '—';
  }
  return String(value);
}

function SmallList({ items, onRemove, renderItem }) {
  if (!items?.length) return <p className="text-sm text-[#5D6B7E]">None added yet.</p>;
  return (
    <ul className="mt-3 space-y-2">
      {items.map((item, idx) => (
        <li key={item.id || idx} className="flex items-start justify-between gap-2 rounded-lg border border-[#E3E1DC] p-3 text-sm text-[#33404F]">
          <div className="min-w-0 flex-1">{renderItem(item)}</div>
          {item.id && onRemove && (
            <button type="button" className="shrink-0 text-[#B42318] hover:underline" onClick={() => onRemove(item.id)} aria-label="Remove">
              <Trash2 size={16} />
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

export default function CareerProfile() {
  const [form, setForm] = useState(EMPTY);
  const [completeness, setCompleteness] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [extensions, setExtensions] = useState(null);
  const [extLoading, setExtLoading] = useState(false);

  const [cvFile, setCvFile] = useState(null);
  const [cvFileError, setCvFileError] = useState('');
  const [cvDragActive, setCvDragActive] = useState(false);
  const [cvImport, setCvImport] = useState(null);
  const [cvBusy, setCvBusy] = useState(false);
  const [decisions, setDecisions] = useState({});
  const cvInputRef = useRef(null);

  // Extension drafts
  const [weDraft, setWeDraft] = useState({ job_title: '', company_name: '', start_date: '', is_current: false, description: '' });
  const [eduDraft, setEduDraft] = useState({ institution_name: '', degree_title: '', field_of_study: '', graduation_date: '' });
  const [certDraft, setCertDraft] = useState({ name: '', issuing_organization: '', issue_date: '', does_not_expire: false });
  const [projDraft, setProjDraft] = useState({ name: '', description: '', project_url: '' });
  const [awardDraft, setAwardDraft] = useState({ title: '', issuer: '', date_received: '' });
  const [langDraft, setLangDraft] = useState({ language: '', proficiency_level: 'intermediate' });
  const [volDraft, setVolDraft] = useState({ organization: '', role: '', start_date: '', description: '' });
  const [memDraft, setMemDraft] = useState({ organization_name: '', membership_type: '', is_current: true });

  const loadExtensions = useCallback(async () => {
    setExtLoading(true);
    try {
      const data = await api.getCompleteProfile();
      setExtensions(data);
    } catch {
      setExtensions(null);
    } finally {
      setExtLoading(false);
    }
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [profile, dashboard] = await Promise.all([
        careerApi.getProfile(),
        careerApi.getDashboard(),
      ]);
      const details = profile.job_seeker_profile || {};
      setForm({
        ...EMPTY,
        first_name: profile.first_name || '',
        last_name: profile.last_name || '',
        location: profile.location || '',
        professional_title: details.professional_title || '',
        professional_summary: details.professional_summary || '',
        desired_position: details.desired_position || '',
        years_of_experience: details.years_of_experience || 0,
        education_level: details.education_level || '',
        skills: parseSkills(details.skills),
        preferred_location: details.preferred_location || '',
        work_authorization: details.work_authorization || '',
        desired_salary_min: details.desired_salary_min ?? '',
        salary_currency: details.salary_currency || 'USD',
        linkedin_url: details.linkedin_url || '',
        github_url: details.github_url || '',
        portfolio_url: details.portfolio_url || '',
      });
      setCompleteness(dashboard.profile_completeness);
      await loadExtensions();
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [loadExtensions]);

  useEffect(() => { load(); }, [load]);

  const set = (field) => (event) => setForm((current) => ({ ...current, [field]: event.target.value }));

  const save = async (event) => {
    event.preventDefault();
    setSaving(true);
    try {
      await careerApi.updateProfile({
        ...form,
        years_of_experience: Number(form.years_of_experience) || 0,
        desired_salary_min: form.desired_salary_min === '' ? null : Number(form.desired_salary_min),
        skills: form.skills.split(',').map((skill) => skill.trim()).filter(Boolean),
      });
      toast.success('Career profile saved. Re-evaluate your matches to use the new facts.');
      await load();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  const resetCvInput = () => {
    if (cvInputRef.current) cvInputRef.current.value = '';
  };

  const openCvPicker = () => {
    if (cvBusy) return;
    cvInputRef.current?.click();
  };

  const handleCvFile = (file) => {
    if (!file) return;
    const extension = getFileExtension(file.name);
    if (!CV_ACCEPTED_EXTENSIONS.includes(extension)) {
      const message = 'Unsupported file type. Use PDF, DOCX, PNG, JPG, TIF, WEBP or BMP.';
      setCvFileError(message);
      toast.error(message);
      resetCvInput();
      return;
    }
    if (file.size > CV_MAX_SIZE) {
      const message = 'File size exceeds 10 MB. Please choose a smaller CV.';
      setCvFileError(message);
      toast.error(message);
      resetCvInput();
      return;
    }
    if (file.size === 0) {
      const message = 'This file is empty. Please choose another CV.';
      setCvFileError(message);
      toast.error(message);
      resetCvInput();
      return;
    }
    setCvFileError('');
    setCvFile(file);
  };

  const clearCvFile = () => {
    setCvFile(null);
    setCvFileError('');
    resetCvInput();
  };

  const handleCvDrop = (event) => {
    event.preventDefault();
    setCvDragActive(false);
    if (cvBusy) return;
    const dropped = event.dataTransfer?.files?.[0];
    if (dropped) handleCvFile(dropped);
  };

  const uploadCv = async () => {
    if (!cvFile) { toast.error('Choose a CV file first.'); return; }
    setCvBusy(true);
    setCvFileError('');
    try {
      const res = await api.createCvImport(cvFile);
      const nextImport = res.import || res;
      setCvImport(nextImport);
      setDecisions({});
      setCvFile(null);
      resetCvInput();
      const count = nextImport?.items?.length || 0;
      if (count === 0) {
        toast.warning('CV text was extracted, but no profile fields could be proposed. Check the extracted text below or try a clearer CV.');
      } else {
        toast.success(`CV analyzed: ${count} item${count === 1 ? '' : 's'} to review before applying anything to your profile.`);
      }
    } catch (err) {
      toast.error(err.message || 'CV upload failed.');
    } finally {
      setCvBusy(false);
    }
  };

  const setDecision = (id, action) => {
    setDecisions((d) => ({ ...d, [id]: { action, value: cvImport?.items?.find((i) => i.id === id)?.value } }));
  };

  const effectiveDecision = (item) => decisions[item.id]?.action || item.decision || 'skip';

  const buildDecisions = () => (cvImport?.items || []).reduce((acc, item) => {
    const decision = decisions[item.id];
    acc[item.id] = {
      action: decision?.action || item.decision || 'skip',
      value: decision?.value !== undefined ? decision.value : item.value,
    };
    return acc;
  }, {});

  const applyCv = async (approveAll) => {
    if (!cvImport) return;
    if (!cvImport.items?.length) {
      toast.error('No reviewable items to apply. Reject this import and try another CV.');
      return;
    }
    setCvBusy(true);
    try {
      const payload = approveAll
        ? { approveAll: true, confirmApproveAll: true }
        : { decisions: buildDecisions() };
      const res = await api.applyCvImport(cvImport.id, payload);
      const appliedCount = res?.summary?.applied?.length ?? 0;
      const skippedCount = res?.summary?.skipped?.length ?? 0;
      if (appliedCount === 0) {
        toast.info(`No items were applied${skippedCount ? ` (${skippedCount} skipped)` : ''}. Your profile was not changed.`);
      } else {
        toast.success(
          `Applied ${appliedCount} item${appliedCount === 1 ? '' : 's'}${skippedCount ? `, skipped ${skippedCount}` : ''}. Profile updated (extracted data is not verified).`
        );
      }
      setCvImport(null);
      clearCvFile();
      setDecisions({});
      await load();
    } catch (err) {
      toast.error(err.message || 'Could not apply changes.');
    } finally {
      setCvBusy(false);
    }
  };

  const rejectCv = async () => {
    if (!cvImport) return;
    setCvBusy(true);
    try {
      await api.rejectCvImport(cvImport.id);
      toast.info('CV import rejected.');
      setCvImport(null);
      clearCvFile();
      setDecisions({});
    } catch (err) {
      toast.error(err.message || 'Could not reject.');
    } finally {
      setCvBusy(false);
    }
  };

  const addWork = async () => {
    if (!weDraft.job_title || !weDraft.company_name || !weDraft.start_date) { toast.error('Job title, company, and start date are required.'); return; }
    try {
      await api.addWorkExperience({ ...weDraft, end_date: weDraft.is_current ? null : weDraft.end_date });
      setWeDraft({ job_title: '', company_name: '', start_date: '', is_current: false, description: '' });
      toast.success('Work experience added.');
      await loadExtensions();
    } catch (err) { toast.error(err.message || 'Could not add.'); }
  };
  const removeWork = async (id) => { try { await api.deleteWorkExperience(id); toast.success('Removed.'); await loadExtensions(); } catch (e) { toast.error(e.message); } };

  const addEdu = async () => {
    if (!eduDraft.institution_name) { toast.error('Institution is required.'); return; }
    try {
      await api.addEducation(eduDraft);
      setEduDraft({ institution_name: '', degree_title: '', field_of_study: '', graduation_date: '' });
      toast.success('Education added.');
      await loadExtensions();
    } catch (err) { toast.error(err.message || 'Could not add.'); }
  };
  const removeEdu = async (id) => { try { await api.deleteEducation(id); toast.success('Removed.'); await loadExtensions(); } catch (e) { toast.error(e.message); } };

  const addCert = async () => {
    if (!certDraft.name || !certDraft.issuing_organization) { toast.error('Name and issuing organization are required.'); return; }
    try { await api.addCertification(certDraft); setCertDraft({ name: '', issuing_organization: '', issue_date: '', does_not_expire: false }); toast.success('Certification added.'); await loadExtensions(); }
    catch (err) { toast.error(err.message || 'Could not add.'); }
  };
  const removeCert = async (id) => { try { await api.deleteCertification(id); toast.success('Removed.'); await loadExtensions(); } catch (e) { toast.error(e.message); } };

  const addProj = async () => {
    if (!projDraft.name || !projDraft.description) { toast.error('Name and description are required.'); return; }
    try { await api.addProject({ ...projDraft, technologies_used: [] }); setProjDraft({ name: '', description: '', project_url: '' }); toast.success('Project added.'); await loadExtensions(); }
    catch (err) { toast.error(err.message || 'Could not add.'); }
  };
  const removeProj = async (id) => { try { await api.deleteProject(id); toast.success('Removed.'); await loadExtensions(); } catch (e) { toast.error(e.message); } };

  const addAward = async () => {
    if (!awardDraft.title || !awardDraft.issuer) { toast.error('Title and issuer are required.'); return; }
    try { await api.addAward(awardDraft); setAwardDraft({ title: '', issuer: '', date_received: '' }); toast.success('Award added.'); await loadExtensions(); }
    catch (err) { toast.error(err.message || 'Could not add.'); }
  };
  const removeAward = async (id) => { try { await api.deleteAward(id); toast.success('Removed.'); await loadExtensions(); } catch (e) { toast.error(e.message); } };

  const addLang = async () => {
    if (!langDraft.language) { toast.error('Language is required.'); return; }
    try { await api.addLanguage(langDraft); setLangDraft({ language: '', proficiency_level: 'intermediate' }); toast.success('Language added.'); await loadExtensions(); }
    catch (err) { toast.error(err.message || 'Could not add.'); }
  };
  const removeLang = async (id) => { try { await api.deleteLanguage(id); toast.success('Removed.'); await loadExtensions(); } catch (e) { toast.error(e.message); } };

  const addVol = async () => {
    if (!volDraft.organization || !volDraft.role) { toast.error('Organization and role are required.'); return; }
    try { await api.addVolunteerExperience(volDraft); setVolDraft({ organization: '', role: '', start_date: '', description: '' }); toast.success('Volunteering added.'); await loadExtensions(); }
    catch (err) { toast.error(err.message || 'Could not add.'); }
  };
  const removeVol = async (id) => { try { await api.deleteVolunteerExperience(id); toast.success('Removed.'); await loadExtensions(); } catch (e) { toast.error(e.message); } };

  const addMem = async () => {
    if (!memDraft.organization_name) { toast.error('Organization is required.'); return; }
    try { await api.addProfessionalMembership(memDraft); setMemDraft({ organization_name: '', membership_type: '', is_current: true }); toast.success('Membership added.'); await loadExtensions(); }
    catch (err) { toast.error(err.message || 'Could not add.'); }
  };
  const removeMem = async (id) => { try { await api.deleteProfessionalMembership(id); toast.success('Removed.'); await loadExtensions(); } catch (e) { toast.error(e.message); } };

  const itemsBySection = useMemo(() => {
    if (!cvImport?.items?.length) return {};
    return cvImport.items.reduce((acc, item) => {
      const key = item.section || 'other';
      if (!acc[key]) acc[key] = [];
      acc[key].push(item);
      return acc;
    }, {});
  }, [cvImport]);

  const cvApprovedCount = (cvImport?.items || []).filter((item) => effectiveDecision(item) === 'approve').length;

  if (loading) return <div className="flex justify-center py-24"><Spinner label="Loading your career profile…" /></div>;
  if (error) return <ErrorState error={error} onRetry={load} />;

  return (
    <div className="mx-auto max-w-[1000px]">
      <p className="career-section-title mb-2">Career profile</p>
      <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A]">The facts behind every match and document.</h1>
      <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-[#5D6B7E]">
        Keep this accurate. Extracted CV data is <strong>not verified</strong> and is never applied without your explicit review.
      </p>

      <div className="mb-6 mt-6 flex flex-wrap items-center gap-3">
        <span className="career-chip career-chip-teal">{completeness?.percent ?? 0}% complete (dashboard)</span>
        {completeness?.missing?.length > 0 && <span className="text-sm text-[#5D6B7E]">Missing: {completeness.missing.join(', ')}</span>}
      </div>

      {/* CV reviewed import */}
      <section className="career-card mb-6 p-6">
        <h2 className="career-display text-xl text-[#0B1C3A]">Import from CV (review before applying)</h2>
        <p className="mt-2 text-sm text-[#5D6B7E]">Drag and drop a PDF, DOCX, or image. We extract text, propose changes grouped by section, then you approve or skip each item. Nothing is saved until you apply.</p>

        <div className="mt-4">
          <div
            role={cvFile ? undefined : 'button'}
            tabIndex={cvFile ? undefined : 0}
            aria-label={cvFile ? undefined : 'Upload your CV'}
            aria-busy={cvBusy}
            onClick={cvFile ? undefined : openCvPicker}
            onKeyDown={cvFile ? undefined : (event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                openCvPicker();
              }
            }}
            onDragEnter={(event) => {
              event.preventDefault();
              if (!cvBusy) setCvDragActive(true);
            }}
            onDragOver={(event) => {
              event.preventDefault();
              if (!cvBusy) setCvDragActive(true);
            }}
            onDragLeave={(event) => {
              event.preventDefault();
              setCvDragActive(false);
            }}
            onDrop={handleCvDrop}
            className={`group relative flex min-h-[112px] w-full items-center justify-center rounded-xl border-2 border-dashed px-4 py-5 transition ${
              cvBusy
                ? 'cursor-wait border-[#D8D5CF] bg-[#F9F8F6] opacity-80'
                : cvDragActive
                  ? 'border-[#0F766E] bg-[#F0FDFA] ring-2 ring-[#0F766E]/15'
                  : cvFile
                    ? 'border-[#C9D2D8] bg-white hover:border-[#9FB8B3]'
                    : 'cursor-pointer border-[#D8D5CF] bg-[#FCFBF9] hover:border-[#9FB8B3] hover:bg-white focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B1C3A]/20'
            }`}
          >
            {cvFile ? (
              <div className="flex w-full flex-wrap items-center gap-3 text-left">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[#E8EDF5] text-[#0B1C3A]">
                  {cvBusy ? <Loader2 size={20} className="animate-spin" /> : <FileText size={20} />}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-[#0B1C3A]" title={cvFile.name}>{cvFile.name}</p>
                  <p className="text-xs text-[#5D6B7E]">
                    {getFileExtension(cvFile.name).replace('.', '').toUpperCase()} · {formatFileSize(cvFile.size)}
                    {cvBusy ? ' · analyzing…' : ' · ready to analyze'}
                  </p>
                </div>
                {!cvBusy && (
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      className="career-btn career-btn-outline career-btn-sm"
                      onClick={(event) => { event.stopPropagation(); openCvPicker(); }}
                    >
                      Replace
                    </button>
                    <button
                      type="button"
                      className="rounded-full p-2 text-[#5D6B7E] transition hover:bg-[#EFEDEA] hover:text-[#0B1C3A]"
                      onClick={(event) => { event.stopPropagation(); clearCvFile(); }}
                      aria-label="Remove selected CV"
                      title="Remove file"
                    >
                      <X size={16} />
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <div className="flex flex-col items-center gap-2 py-1 text-center">
                <span className={`flex h-12 w-12 items-center justify-center rounded-full bg-[#E8EDF5] text-[#0B1C3A] transition ${cvDragActive ? 'scale-105 bg-[#CCFBF1] text-[#0F766E]' : 'group-hover:bg-[#DCE7F3]'}`}>
                  <Upload size={22} className={cvDragActive ? 'animate-bounce' : ''} />
                </span>
                <p className="text-sm font-semibold text-[#0B1C3A]">
                  {cvDragActive ? 'Drop your CV to select it' : (
                    <>Drag &amp; drop your CV here, or <span className="text-[#0F766E] underline underline-offset-2">browse files</span></>
                  )}
                </p>
                <p className="text-xs text-[#5D6B7E]">PDF, DOCX, PNG, JPG, TIF, WEBP or BMP · up to 10 MB</p>
              </div>
            )}
          </div>
          <input
            ref={cvInputRef}
            type="file"
            accept={CV_ACCEPT_ATTR}
            className="hidden"
            onChange={(event) => {
              const selected = event.target.files?.[0];
              handleCvFile(selected);
              event.target.value = '';
            }}
          />
          {cvFileError && (
            <p role="alert" className="mt-2 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-[#B42318]">
              <AlertCircle size={14} className="mt-0.5 shrink-0" />
              <span>{cvFileError}</span>
            </p>
          )}
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-[#5D6B7E]">Nothing is saved to your profile until you review and approve each item.</p>
            <button type="button" className="career-btn career-btn-primary career-btn-sm min-w-[132px]" onClick={uploadCv} disabled={cvBusy || !cvFile}>
              {cvBusy ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />}
              {cvBusy ? 'Analyzing CV…' : 'Analyze CV'}
            </button>
          </div>
        </div>

        {cvImport && (
          <div className="mt-6 rounded-lg border border-[#E3E1DC] bg-[#F9F8F6] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="min-w-0 truncate text-sm font-semibold text-[#0B1C3A]" title={cvImport.original_filename || undefined}>
                Review items{cvImport.original_filename ? ` from ${cvImport.original_filename}` : ''} (provenance: {cvImport.provenance?.parser || 'unknown'}, not verified)
              </p>
              <div className="flex flex-wrap gap-2">
                {(cvImport.items?.length || 0) > 0 && (
                  <>
                    <button type="button" className="career-btn career-btn-primary career-btn-sm" onClick={() => applyCv(false)} disabled={cvBusy || cvApprovedCount === 0}>
                      Apply approved ({cvApprovedCount})
                    </button>
                    <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={() => applyCv(true)} disabled={cvBusy}>Approve all & apply</button>
                  </>
                )}
                <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={rejectCv} disabled={cvBusy}><X size={14} />Reject import</button>
              </div>
            </div>
            {(cvImport.items?.length || 0) === 0 && (
              <div className="mt-3 space-y-2 text-sm text-[#5D6B7E]">
                <p>No reviewable profile fields were detected in this CV. Nothing was applied to your profile.</p>
                {cvImport.extracted_text && (
                  <details className="rounded border border-[#E3E1DC] bg-white p-3">
                    <summary className="cursor-pointer text-xs font-semibold text-[#0B1C3A]">Show extracted text</summary>
                    <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words text-xs text-[#33404F]">{cvImport.extracted_text}</pre>
                  </details>
                )}
              </div>
            )}
            {Object.entries(itemsBySection).map(([section, items]) => (
              <div key={section} className="mt-4">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[#5D6B7E]">{section.replace(/_/g, ' ')}</h3>
                <div className="mt-2 space-y-2">
                  {items.map((item) => {
                    const current = effectiveDecision(item);
                    return (
                      <div key={item.id} className="rounded-lg border border-[#E3E1DC] bg-white p-3">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <p className="text-sm font-medium text-[#0B1C3A]">{item.label || item.field || item.id}</p>
                              {item.conflict !== 'none' && <span className="inline-block rounded bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">{item.conflict}</span>}
                              {item.confidence && <span className="inline-block rounded bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-700">confidence: {item.confidence}</span>}
                            </div>
                            <p className="mt-1 text-xs text-[#5D6B7E]">{item.note}</p>
                            <p className="mt-2 whitespace-pre-wrap break-words text-xs text-[#0B1C3A]"><span className="font-semibold text-[#5D6B7E]">Proposed: </span>{formatCvValue(item.value)}</p>
                            {item.existing !== null && item.existing !== undefined && formatCvValue(item.existing) !== '—' && (
                              <p className="mt-1 whitespace-pre-wrap break-words text-xs text-[#5D6B7E]"><span className="font-semibold">Current: </span>{formatCvValue(item.existing)}</p>
                            )}
                          </div>
                          <div className="flex gap-2">
                            {['approve', 'skip', 'reject'].map((act) => (
                              <button key={act} type="button" onClick={() => setDecision(item.id, act)}
                                className={`rounded px-2 py-1 text-xs font-semibold ${current === act ? 'bg-[#0B1C3A] text-white' : 'bg-[#E8E6E1] text-[#33404F]'}`}>
                                {act}
                              </button>
                            ))}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <form onSubmit={save} className="space-y-6">
        <section className="career-card p-6">
          <h2 className="career-display text-xl text-[#0B1C3A]">Professional identity</h2>
          <div className="mt-5 grid gap-5 sm:grid-cols-2">
            <div><label className="career-label" htmlFor="first_name">First name</label><input id="first_name" className="career-input" value={form.first_name} onChange={set('first_name')} required /></div>
            <div><label className="career-label" htmlFor="last_name">Last name</label><input id="last_name" className="career-input" value={form.last_name} onChange={set('last_name')} required /></div>
            <div><label className="career-label" htmlFor="professional_title">Professional headline</label><input id="professional_title" className="career-input" value={form.professional_title} onChange={set('professional_title')} placeholder="Backend software engineer" /></div>
            <div><label className="career-label" htmlFor="desired_position">Target role</label><input id="desired_position" className="career-input" value={form.desired_position} onChange={set('desired_position')} placeholder="Backend engineer" /></div>
            <div><label className="career-label" htmlFor="location">Current location</label><input id="location" className="career-input" value={form.location} onChange={set('location')} placeholder="Kigali, Rwanda" /></div>
            <div><label className="career-label" htmlFor="preferred_location">Preferred work location</label><input id="preferred_location" className="career-input" value={form.preferred_location} onChange={set('preferred_location')} placeholder="Remote, Kigali" /></div>
          </div>
          <div className="mt-5">
            <label className="career-label" htmlFor="professional_summary">Professional summary</label>
            <textarea id="professional_summary" className="career-textarea" value={form.professional_summary} onChange={set('professional_summary')} placeholder="What you do, the problems you solve, and evidence of your impact." />
            <p className="career-help">This text may be reused in generated documents. Write only what is true.</p>
          </div>
        </section>

        <section className="career-card p-6">
          <h2 className="career-display text-xl text-[#0B1C3A]">Experience and skills</h2>
          <div className="mt-5 grid gap-5 sm:grid-cols-3">
            <div><label className="career-label" htmlFor="years">Years of experience</label><input id="years" type="number" min="0" max="60" className="career-input" value={form.years_of_experience} onChange={set('years_of_experience')} /></div>
            <div>
              <label className="career-label" htmlFor="education_level">Highest education</label>
              <select id="education_level" className="career-select" value={form.education_level} onChange={set('education_level')}>
                <option value="">Not specified</option>
                <option value="high_school">High school</option>
                <option value="diploma">Diploma</option>
                <option value="bachelor">Bachelor’s degree</option>
                <option value="master">Master’s degree</option>
                <option value="phd">PhD</option>
              </select>
            </div>
            <div><label className="career-label" htmlFor="work_authorization">Work authorisation</label><input id="work_authorization" className="career-input" value={form.work_authorization} onChange={set('work_authorization')} placeholder="Citizen, permanent resident…" /></div>
          </div>
          <div className="mt-5">
            <label className="career-label" htmlFor="skills">Skills (comma separated)</label>
            <textarea id="skills" className="career-textarea !min-h-[90px]" value={form.skills} onChange={set('skills')} placeholder="Python, Flask, PostgreSQL, Docker" />
          </div>
          <div className="mt-5 grid gap-5 sm:grid-cols-3">
            <div><label className="career-label" htmlFor="linkedin_url">LinkedIn</label><input id="linkedin_url" type="url" className="career-input" value={form.linkedin_url} onChange={set('linkedin_url')} /></div>
            <div><label className="career-label" htmlFor="github_url">GitHub</label><input id="github_url" type="url" className="career-input" value={form.github_url} onChange={set('github_url')} /></div>
            <div><label className="career-label" htmlFor="portfolio_url">Portfolio</label><input id="portfolio_url" type="url" className="career-input" value={form.portfolio_url} onChange={set('portfolio_url')} /></div>
          </div>
        </section>

        <section className="career-card p-6">
          <h2 className="career-display text-xl text-[#0B1C3A]">Compensation expectation</h2>
          <div className="mt-5 grid gap-5 sm:grid-cols-3">
            <div className="sm:col-span-2"><label className="career-label" htmlFor="desired_salary_min">Minimum (optional)</label><input id="desired_salary_min" type="number" min="0" className="career-input" value={form.desired_salary_min} onChange={set('desired_salary_min')} /></div>
            <div>
              <label className="career-label" htmlFor="salary_currency">Currency</label>
              <select id="salary_currency" className="career-select" value={form.salary_currency} onChange={set('salary_currency')}>
                {['USD', 'RWF', 'KES', 'EUR', 'GBP', 'NGN', 'GHS', 'ZAR'].map((currency) => <option key={currency}>{currency}</option>)}
              </select>
            </div>
          </div>
        </section>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="text-xs text-[#5D6B7E]">Detailed sections below use saved records (manage via full profile tools where available).</span>
          <button type="submit" className="career-btn career-btn-primary" disabled={saving}><Save size={16} />{saving ? 'Saving…' : 'Save career profile'}</button>
        </div>
      </form>

      {/* Extensions editable sections */}
      <section className="career-card mt-6 p-6">
        <div className="flex items-center justify-between gap-2">
          <h2 className="career-display text-xl text-[#0B1C3A]">Structured sections (edit)</h2>
          <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={loadExtensions} disabled={extLoading}>Refresh</button>
        </div>
        <p className="mt-2 text-sm text-[#5D6B7E]">Add key facts here. Do not add fabricated details. Completion reflects real saved data.</p>
        {extLoading && <div className="mt-4"><Spinner label="Loading sections…" /></div>}
        {!extLoading && extensions && (
          <div className="mt-6 grid gap-8 lg:grid-cols-2">
            <div>
              <h3 className="text-sm font-semibold text-[#0B1C3A]">Work experience</h3>
              <SmallList items={extensions.work_experiences} onRemove={removeWork} renderItem={(e) => <><strong>{e.job_title}</strong> at {e.company_name}{e.start_date ? ` (${e.start_date})` : ''}</>} />
              <div className="mt-3 space-y-2 rounded-lg bg-[#F9F8F6] p-3">
                <input className="career-input" placeholder="Job title *" value={weDraft.job_title} onChange={(e) => setWeDraft((d) => ({ ...d, job_title: e.target.value }))} />
                <input className="career-input" placeholder="Company *" value={weDraft.company_name} onChange={(e) => setWeDraft((d) => ({ ...d, company_name: e.target.value }))} />
                <input className="career-input" type="date" placeholder="Start date *" value={weDraft.start_date} onChange={(e) => setWeDraft((d) => ({ ...d, start_date: e.target.value }))} />
                <label className="flex items-center gap-2 text-xs text-[#33404F]"><input type="checkbox" checked={weDraft.is_current} onChange={(e) => setWeDraft((d) => ({ ...d, is_current: e.target.checked }))} />Current role</label>
                {!weDraft.is_current && <input className="career-input" type="date" placeholder="End date" value={weDraft.end_date || ''} onChange={(e) => setWeDraft((d) => ({ ...d, end_date: e.target.value }))} />}
                <textarea className="career-textarea !min-h-[60px]" placeholder="Description (optional)" value={weDraft.description} onChange={(e) => setWeDraft((d) => ({ ...d, description: e.target.value }))} />
                <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={addWork}><Plus size={14} />Add work</button>
              </div>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-[#0B1C3A]">Education</h3>
              <SmallList items={extensions.educations} onRemove={removeEdu} renderItem={(e) => <><strong>{e.degree_title || e.degree_type || 'Education'}</strong> — {e.institution_name}</>} />
              <div className="mt-3 space-y-2 rounded-lg bg-[#F9F8F6] p-3">
                <input className="career-input" placeholder="Institution *" value={eduDraft.institution_name} onChange={(e) => setEduDraft((d) => ({ ...d, institution_name: e.target.value }))} />
                <input className="career-input" placeholder="Degree / title" value={eduDraft.degree_title} onChange={(e) => setEduDraft((d) => ({ ...d, degree_title: e.target.value }))} />
                <input className="career-input" placeholder="Field of study" value={eduDraft.field_of_study} onChange={(e) => setEduDraft((d) => ({ ...d, field_of_study: e.target.value }))} />
                <input className="career-input" type="date" placeholder="Graduation date" value={eduDraft.graduation_date} onChange={(e) => setEduDraft((d) => ({ ...d, graduation_date: e.target.value }))} />
                <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={addEdu}><Plus size={14} />Add education</button>
              </div>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-[#0B1C3A]">Certifications</h3>
              <SmallList items={extensions.certifications} onRemove={removeCert} renderItem={(e) => <>{e.name} ({e.issuing_organization})</>} />
              <div className="mt-3 space-y-2 rounded-lg bg-[#F9F8F6] p-3">
                <input className="career-input" placeholder="Name *" value={certDraft.name} onChange={(e) => setCertDraft((d) => ({ ...d, name: e.target.value }))} />
                <input className="career-input" placeholder="Issuer *" value={certDraft.issuing_organization} onChange={(e) => setCertDraft((d) => ({ ...d, issuing_organization: e.target.value }))} />
                <input className="career-input" type="date" value={certDraft.issue_date} onChange={(e) => setCertDraft((d) => ({ ...d, issue_date: e.target.value }))} />
                <label className="flex items-center gap-2 text-xs text-[#33404F]"><input type="checkbox" checked={certDraft.does_not_expire} onChange={(e) => setCertDraft((d) => ({ ...d, does_not_expire: e.target.checked }))} />Does not expire</label>
                <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={addCert}><Plus size={14} />Add certification</button>
              </div>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-[#0B1C3A]">Projects</h3>
              <SmallList items={extensions.projects} onRemove={removeProj} renderItem={(e) => <strong>{e.name}</strong>} />
              <div className="mt-3 space-y-2 rounded-lg bg-[#F9F8F6] p-3">
                <input className="career-input" placeholder="Project name *" value={projDraft.name} onChange={(e) => setProjDraft((d) => ({ ...d, name: e.target.value }))} />
                <textarea className="career-textarea !min-h-[60px]" placeholder="Description *" value={projDraft.description} onChange={(e) => setProjDraft((d) => ({ ...d, description: e.target.value }))} />
                <input className="career-input" placeholder="Project URL" value={projDraft.project_url} onChange={(e) => setProjDraft((d) => ({ ...d, project_url: e.target.value }))} />
                <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={addProj}><Plus size={14} />Add project</button>
              </div>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-[#0B1C3A]">Awards</h3>
              <SmallList items={extensions.awards} onRemove={removeAward} renderItem={(e) => <>{e.title}{e.issuer ? ` — ${e.issuer}` : ''}</>} />
              <div className="mt-3 space-y-2 rounded-lg bg-[#F9F8F6] p-3">
                <input className="career-input" placeholder="Title *" value={awardDraft.title} onChange={(e) => setAwardDraft((d) => ({ ...d, title: e.target.value }))} />
                <input className="career-input" placeholder="Issuer *" value={awardDraft.issuer} onChange={(e) => setAwardDraft((d) => ({ ...d, issuer: e.target.value }))} />
                <input className="career-input" type="date" value={awardDraft.date_received} onChange={(e) => setAwardDraft((d) => ({ ...d, date_received: e.target.value }))} />
                <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={addAward}><Plus size={14} />Add award</button>
              </div>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-[#0B1C3A]">Languages</h3>
              <SmallList items={extensions.languages} onRemove={removeLang} renderItem={(e) => <>{e.language} ({e.proficiency_level})</>} />
              <div className="mt-3 space-y-2 rounded-lg bg-[#F9F8F6] p-3">
                <input className="career-input" placeholder="Language *" value={langDraft.language} onChange={(e) => setLangDraft((d) => ({ ...d, language: e.target.value }))} />
                <select className="career-select" value={langDraft.proficiency_level} onChange={(e) => setLangDraft((d) => ({ ...d, proficiency_level: e.target.value }))}>
                  <option value="basic">Basic</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option><option value="fluent">Fluent</option><option value="native">Native</option>
                </select>
                <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={addLang}><Plus size={14} />Add language</button>
              </div>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-[#0B1C3A]">Volunteering</h3>
              <SmallList items={extensions.volunteer_experiences} onRemove={removeVol} renderItem={(e) => <>{e.role} at {e.organization}</>} />
              <div className="mt-3 space-y-2 rounded-lg bg-[#F9F8F6] p-3">
                <input className="career-input" placeholder="Organization *" value={volDraft.organization} onChange={(e) => setVolDraft((d) => ({ ...d, organization: e.target.value }))} />
                <input className="career-input" placeholder="Role *" value={volDraft.role} onChange={(e) => setVolDraft((d) => ({ ...d, role: e.target.value }))} />
                <input className="career-input" type="date" value={volDraft.start_date} onChange={(e) => setVolDraft((d) => ({ ...d, start_date: e.target.value }))} />
                <textarea className="career-textarea !min-h-[60px]" placeholder="Description" value={volDraft.description} onChange={(e) => setVolDraft((d) => ({ ...d, description: e.target.value }))} />
                <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={addVol}><Plus size={14} />Add volunteering</button>
              </div>
            </div>
            <div>
              <h3 className="text-sm font-semibold text-[#0B1C3A]">Memberships</h3>
              <SmallList items={extensions.professional_memberships} onRemove={removeMem} renderItem={(e) => <>{e.organization_name}{e.membership_type ? ` (${e.membership_type})` : ''}</>} />
              <div className="mt-3 space-y-2 rounded-lg bg-[#F9F8F6] p-3">
                <input className="career-input" placeholder="Organization *" value={memDraft.organization_name} onChange={(e) => setMemDraft((d) => ({ ...d, organization_name: e.target.value }))} />
                <input className="career-input" placeholder="Membership type" value={memDraft.membership_type} onChange={(e) => setMemDraft((d) => ({ ...d, membership_type: e.target.value }))} />
                <label className="flex items-center gap-2 text-xs text-[#33404F]"><input type="checkbox" checked={memDraft.is_current} onChange={(e) => setMemDraft((d) => ({ ...d, is_current: e.target.checked }))} />Current</label>
                <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={addMem}><Plus size={14} />Add membership</button>
              </div>
            </div>
          </div>
        )}
        {!extLoading && !extensions && <p className="mt-3 text-sm text-[#5D6B7E]">Could not load detailed sections right now.</p>}
      </section>
    </div>
  );
}
