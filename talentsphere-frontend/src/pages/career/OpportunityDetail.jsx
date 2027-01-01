import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle, ArrowLeft, ArrowUpRight, Building2, CalendarClock, CheckCircle2,
  Clock3, ExternalLink, FileText, Flag, Mail, MapPin, MessageSquareText, PenLine,
  ScanSearch, Send, Wand2, Wallet,
} from 'lucide-react';
import { toast } from 'sonner';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  APPLICATION_STATUS_LABELS, careerApi, deadlineLabel, formatDate,
} from '../../services/career';
import { useAuthStore } from '../../stores/authStore';
import {
  ApplyModeBadge, EligibilityBadge, EmptyState, ErrorState,
  MatchScore, Modal, SaveButton, ShareOpportunity, Spinner,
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

/* Skills arrive as an array from the unified API, but older listings may hold
   a JSON string or a comma-separated string. Normalise every shape so the
   detail page never renders raw JSON or drops legacy skills. */
function normalizeSkills(value) {
  if (value === null || value === undefined || value === '') return [];
  if (typeof value === 'string') {
    const trimmed = value.trim();
    if (!trimmed) return [];
    if (trimmed.startsWith('[') || trimmed.startsWith('"')) {
      try {
        return normalizeSkills(JSON.parse(trimmed));
      } catch {
        return normalizeSkills(trimmed.split(/[,;\r\n]+/));
      }
    }
    return normalizeSkills(trimmed.split(/[,;\r\n]+/));
  }
  const list = Array.isArray(value) ? value : [value];
  const seen = new Set();
  return list
    .map((entry) => {
      if (entry === null || entry === undefined) return '';
      if (typeof entry === 'object') {
        return String(entry.name || entry.label || entry.value || entry.skill || '').trim();
      }
      return String(entry).trim();
    })
    .filter((skill) => {
      if (!skill) return false;
      const key = skill.toLowerCase();
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

/* Keys already presented in the Skills & requirements section. Keeping them
   out of the category-details grid avoids repeating the same values twice. */
const REQUIREMENT_DETAIL_KEYS = new Set([
  'skills', 'required_skills', 'preferred_skills',
  'study_level', 'education_level', 'education_requirement', 'field_of_study',
  'min_gpa', 'max_age', 'eligible_countries', 'nationality_requirements',
  'gender_requirements', 'other_requirements', 'eligibility_summary',
  'years_experience_min', 'years_experience_max', 'work_mode', 'location_type',
  'experience_level', 'deadline', 'application_deadline',
]);

const DISPLAY_VALUE_LABELS = {
  'full-time': 'Full-time',
  full_time: 'Full-time',
  'part-time': 'Part-time',
  part_time: 'Part-time',
  'on-site': 'On-site',
  on_site: 'On-site',
  remote: 'Remote',
  hybrid: 'Hybrid',
  entry: 'Entry level',
  mid: 'Mid level',
  senior: 'Senior',
  lead: 'Lead',
  executive: 'Executive',
  bachelor: "Bachelor's degree",
  bachelors: "Bachelor's degree",
  master: "Master's degree",
  masters: "Master's degree",
  phd: 'PhD',
  doctorate: 'PhD',
  undergraduate: 'Undergraduate',
  graduate: 'Graduate',
  postgraduate: 'Postgraduate',
  high_school: 'High school',
  associate: "Associate's degree",
  diploma: 'Diploma',
  vocational: 'Vocational',
};

const GENDER_LABELS = {
  any: 'All applicants',
  all: 'All applicants',
  male: 'Male applicants',
  female: 'Female applicants',
  other: 'Other applicants',
};

/* Detail rows with select/enum values arrive as raw option keys. Keep the
   labels consistent with the discovery filters and the composer. */
const ENUM_DETAIL_KEYS = new Set([
  'employment_type', 'funding_type', 'delivery_format', 'event_format',
  'event_category', 'procurement_category', 'partnership_type', 'award_category',
  'target_stage', 'individual_or_team',
]);

const DETAIL_VALUE_LABELS = {
  funding_type: {
    full: 'Fully funded',
    partial: 'Partially funded',
    'tuition-only': 'Tuition only',
    'living-expenses': 'Living expenses',
    other: 'Other',
  },
  individual_or_team: {
    individual: 'Individual',
    team: 'Team',
    both: 'Individual or team',
  },
};

function formatDetailFactValue(fact) {
  if (!ENUM_DETAIL_KEYS.has(fact.key)) return fact.value;
  const raw = String(fact.value ?? '').trim();
  if (!raw) return raw;
  return DETAIL_VALUE_LABELS[fact.key]?.[raw.toLowerCase()] || humanizeValue(raw);
}

/* Treat empty collections like missing values so a fallback field can be used. */
function firstFilled(...values) {
  for (const value of values) {
    if (value === undefined || value === null) continue;
    if (typeof value === 'string' && !value.trim()) continue;
    if (Array.isArray(value) && value.length === 0) continue;
    if (typeof value === 'object' && !Array.isArray(value) && Object.keys(value).length === 0) continue;
    return value;
  }
  return undefined;
}

function humanizeToken(value) {
  const text = String(value ?? '').trim();
  if (!text) return '';
  const known = DISPLAY_VALUE_LABELS[text.toLowerCase()];
  if (known) return known;
  if (text.includes(' ')) {
    return text.charAt(0) === text.charAt(0).toLowerCase()
      ? `${text.charAt(0).toUpperCase()}${text.slice(1)}`
      : text;
  }
  return text
    .split(/[_-]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function humanizeValue(value) {
  if (value === null || value === undefined || value === '') return '';
  if (Array.isArray(value)) return value.map(humanizeValue).filter(Boolean).join(', ');
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (typeof value === 'object') return humanizeValue(value.name || value.label || value.value || '');
  const text = String(value).trim();
  if (!text) return '';
  if (text.includes(',')) {
    return text.split(',').map((part) => humanizeToken(part)).filter(Boolean).join(', ');
  }
  return humanizeToken(text);
}

function plainText(value) {
  if (value === null || value === undefined) return '';
  if (Array.isArray(value)) return value.map((entry) => String(entry ?? '').trim()).filter(Boolean).join('\n');
  if (typeof value === 'object') return plainText(value.name || value.label || value.value || '');
  return String(value).trim();
}

function SectionHeading({ children }) {
  return (
    <div className="flex items-center gap-3">
      <span className="h-5 w-1 shrink-0 rounded-full bg-[#3ECFB2]" aria-hidden="true" />
      <h2 className="career-display text-[24px] leading-tight text-[#0B1C3A] sm:text-[28px]">{children}</h2>
    </div>
  );
}

function FactGrid({ items, className = '' }) {
  const rows = items.filter((item) => item.value !== undefined && item.value !== null && String(item.value).trim() !== '');
  if (!rows.length) return null;
  return (
    <dl className={`grid gap-3 sm:grid-cols-2 ${className}`}>
      {rows.map((item) => (
        <div
          key={item.key || item.label}
          className={`rounded-xl border border-[#ECEAE4] bg-[#FAF9F6] px-4 py-3.5 ${item.wide ? 'sm:col-span-2' : ''}`}
        >
          <dt className="text-[12px] font-semibold uppercase tracking-[0.09em] text-[#6E7785]">{item.label}</dt>
          <dd className="mt-1.5 whitespace-pre-line break-words text-[15px] font-medium leading-7 text-[#1D2939]">{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function SkillGroup({ title, skills, tone = 'required' }) {
  if (!skills.length) return null;
  const toneStyles = tone === 'preferred'
    ? { pill: 'border-[#BFE3D8] bg-[#F4FBF9] text-[#125E50]', dot: 'bg-[#3ECFB2]' }
    : { pill: 'border-[#CFDBEB] bg-white text-[#0B1C3A]', dot: 'bg-[#1F9C86]' };
  return (
    <div className="rounded-2xl border border-[#E9E7E1] bg-[#FAF9F6] p-4 sm:p-5">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-[13px] font-semibold uppercase tracking-[0.1em] text-[#5D6B7E]">{title}</h3>
        <span className="rounded-full bg-white px-2 py-0.5 text-[12px] font-semibold text-[#6E7785] ring-1 ring-[#E6E3DC]">
          {skills.length}
        </span>
      </div>
      <ul className="mt-3.5 flex flex-wrap gap-2.5">
        {skills.map((skill) => (
          <li
            key={skill}
            className={`inline-flex max-w-full items-center gap-2 rounded-xl border px-3.5 py-2 text-[15px] font-medium leading-6 ${toneStyles.pill}`}
          >
            <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${toneStyles.dot}`} aria-hidden="true" />
            <span className="break-words">{skill}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function MatchBreakdown({ match }) {
  if (!match) return null;
  const criteria = match.breakdown?.criteria || [];
  return (
    <section className="career-card p-6 sm:p-8" aria-label="Match explanation">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <SectionHeading>Why this score</SectionHeading>
          <p className="mt-2 text-[13px] text-[#6E7785]">Criteria version {match.scoring_version} · relevance, not a prediction</p>
        </div>
        <EligibilityBadge status={match.eligibility_status} />
      </div>
      <p className="mt-5 text-[16px] leading-8 text-[#33404F]">{match.explanation}</p>
      <div className="mt-6 space-y-5">
        {criteria.map((criterion) => (
          <div key={criterion.key}>
            <div className="flex items-center justify-between gap-3 text-[15px]">
              <span className="font-semibold text-[#0B1C3A]">{criterion.label}</span>
              <span className="text-[#5D6B7E]">{criterion.points} / {criterion.weight}</span>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-[#E8E6E1]">
              <div className="h-full rounded-full bg-[#3ECFB2]" style={{ width: `${Math.round(criterion.ratio * 100)}%` }} />
            </div>
            <p className="mt-2 text-[14px] leading-6 text-[#5D6B7E]">{criterion.evidence}</p>
          </div>
        ))}
      </div>
      {match.missing_requirements?.length > 0 && (
        <div className="mt-6 rounded-2xl bg-[#FDECEA] p-5">
          <h3 className="flex items-center gap-2 text-[15px] font-semibold text-[#B42318]"><AlertTriangle size={17} />Requirements to check</h3>
          <ul className="mt-2.5 list-disc space-y-1.5 pl-5 text-[15px] leading-7 text-[#8F1D14]">
            {match.missing_requirements.map((item) => <li key={item}>{item}</li>)}
          </ul>
        </div>
      )}
      {match.improvement_actions?.length > 0 && (
        <div className="mt-4 rounded-2xl bg-[#E3F7F1] p-5">
          <h3 className="text-[15px] font-semibold text-[#0B1C3A]">How to improve your position</h3>
          <ul className="mt-2.5 list-disc space-y-1.5 pl-5 text-[15px] leading-7 text-[#33404F]">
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

  const details = item.details || {};
  const requirements = item.requirements || {};
  const requiredSkills = normalizeSkills(firstFilled(
    requirements.skills,
    details.required_skills,
    details.skills,
  ));
  const preferredSkills = normalizeSkills(firstFilled(
    requirements.preferred_skills,
    details.preferred_skills,
  ));

  const detailFacts = opportunityDetailFacts(item, fieldMetadata)
    .filter((fact) => !REQUIREMENT_DETAIL_KEYS.has(fact.key));
  const detailGridItems = detailFacts.map((fact) => {
    const value = formatDetailFactValue(fact);
    return {
      ...fact,
      value,
      wide: typeof value === 'string' && (value.length > 90 || value.includes('\n')),
    };
  });

  const requirementItems = [];
  const addRequirement = (label, value, options = {}) => {
    if (value === undefined || value === null || String(value).trim() === '') return;
    requirementItems.push({ label, value, ...options });
  };

  const minYears = Number(firstFilled(requirements.years_experience_min, details.years_experience_min)) || 0;
  const maxYears = Number(firstFilled(requirements.years_experience_max, details.years_experience_max)) || 0;
  if (minYears > 0 || maxYears > 0) {
    let value;
    if (minYears && maxYears && maxYears > minYears) {
      value = `${minYears}–${maxYears} years`;
    } else if (minYears) {
      value = `${minYears}+ ${minYears === 1 ? 'year' : 'years'}`;
    } else {
      value = `Up to ${maxYears} ${maxYears === 1 ? 'year' : 'years'}`;
    }
    addRequirement('Experience', value);
  }

  if (item.kind === 'job' || details.experience_level) {
    addRequirement(
      'Experience level',
      humanizeValue(firstFilled(requirements.experience_level, details.experience_level, item.experience_level)),
    );
  }

  const education = humanizeValue(firstFilled(
    requirements.education_level,
    requirements.study_level,
    details.study_level,
    details.education_requirement,
    details.education_level,
  ));
  addRequirement('Education', education, { wide: education.length > 70 });

  const fieldOfStudy = humanizeValue(firstFilled(
    requirements.field_of_study,
    details.field_of_study,
  ));
  addRequirement('Field of study', fieldOfStudy, { wide: fieldOfStudy.length > 70 });

  const rawNationality = firstFilled(
    requirements.nationality_requirements,
    details.eligible_countries,
    details.nationality_requirements,
  );
  const nationality = humanizeValue(rawNationality);
  addRequirement('Nationality', nationality, { wide: nationality.length > 70 });

  const rawGender = firstFilled(requirements.gender_requirements, details.gender_requirements);
  const genderKey = String(rawGender ?? '').trim().toLowerCase();
  if (genderKey && !['any', 'all', 'open', 'open_to_all', 'open to all'].includes(genderKey)) {
    addRequirement('Gender', GENDER_LABELS[genderKey] || humanizeValue(rawGender));
  }

  const minGpa = firstFilled(requirements.min_gpa, details.min_gpa);
  if (minGpa !== undefined) addRequirement('Minimum GPA', plainText(minGpa));

  const maxAge = firstFilled(requirements.max_age, details.max_age);
  if (maxAge !== undefined) {
    addRequirement('Maximum age', Number.isFinite(Number(maxAge)) ? `${Number(maxAge)} years` : plainText(maxAge));
  }

  const otherRequirements = plainText(firstFilled(
    requirements.other_requirements,
    details.other_requirements,
  ));
  addRequirement('Other requirements', otherRequirements, {
    wide: otherRequirements.length > 80 || otherRequirements.includes('\n'),
  });

  const rawWorkMode = firstFilled(details.work_mode, details.location_type, item.location?.type);
  const workModeKey = String(rawWorkMode ?? '').trim().toLowerCase();
  if (['on-site', 'on_site', 'hybrid', 'remote'].includes(workModeKey)) {
    addRequirement('Work mode', humanizeValue(rawWorkMode));
  }

  const hasSkills = requiredSkills.length > 0 || preferredSkills.length > 0;
  const hasRequirements = hasSkills || requirementItems.length > 0;
  const hasBothSkillGroups = requiredSkills.length > 0 && preferredSkills.length > 0;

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
  const daysLeft = item.days_until_deadline;
  const deadlinePassed = typeof daysLeft === 'number' && daysLeft < 0;
  const deadlineIsUrgent = typeof daysLeft === 'number' && daysLeft >= 0 && daysLeft <= 7;

  const heroMeta = [
    item.location?.display && { icon: MapPin, text: item.location.display },
    item.compensation?.display && { icon: Wallet, text: item.compensation.display },
    item.deadline && {
      icon: CalendarClock,
      text: `Deadline ${formatDate(item.deadline)}`,
      hint: deadlinePassed ? 'Deadline passed' : deadlineLabel(item),
      urgent: deadlineIsUrgent || deadlinePassed,
    },
    item.posted_at && { icon: Clock3, text: `Listed ${formatDate(item.posted_at)}` },
  ].filter(Boolean);

  const trackExternalClick = () => {
    if (!isAuthenticated || user?.role !== 'job_seeker') return;
    careerApi.trackExternalApplyClick(kind, refId).catch(() => {});
  };

  return (
    <div className="opportunity-detail mx-auto max-w-[1180px] px-4 py-8 sm:px-6 lg:px-8 lg:py-12">
      <button type="button" className="career-btn career-btn-ghost career-btn-sm mb-6 !px-3 !py-2 !text-[14px]" onClick={() => navigate(-1)}>
        <ArrowLeft size={17} />Back to results
      </button>

      {isPreview && (
        <div className="mb-6 flex items-start gap-3 rounded-2xl border border-[#E5C07B] bg-[#FFF8E6] px-5 py-4 text-[15px] leading-7 text-[#6B4E16]">
          <AlertTriangle size={20} className="mt-0.5 shrink-0" />
          <p>
            <strong className="font-semibold">Preview only.</strong> This listing is not public
            (status: {previewStatus.label}), so only the owning organisation and admins can see it.
            Candidate actions such as saving, matching, applying and reporting are hidden.
          </p>
        </div>
      )}

      <header className="career-card relative mb-7 overflow-hidden">
        <div className="absolute inset-x-0 top-0 h-1.5 bg-gradient-to-r from-[#0B1C3A] via-[#1F9C86] to-[#3ECFB2]" aria-hidden="true" />
        <div className="p-6 pt-7 sm:p-8 sm:pt-9 lg:p-10">
          <div className="flex flex-col gap-7 lg:flex-row lg:items-start lg:justify-between">
            <div className="min-w-0 max-w-3xl">
              <div className="flex flex-wrap items-center gap-2">
                <span className="career-chip career-chip-navy !px-3 !py-1 !text-[13px]">{item.opportunity_type_label}</span>
                {isPreview && (
                  <span className={`inline-flex rounded-full px-3 py-1 text-[13px] font-semibold ${previewStatus.chip}`}>
                    {previewStatus.label}
                  </span>
                )}
                {item.source?.verified && <span className="career-chip career-chip-teal !px-3 !py-1 !text-[13px]">Verified source</span>}
                {item.source?.is_external && <span className="career-chip career-chip-outline !px-3 !py-1 !text-[13px]">External listing</span>}
              </div>
              <h1 className="career-display mt-4 break-words text-[32px] leading-[1.1] text-[#0B1C3A] sm:text-[42px]">{item.title}</h1>
              <p className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-[16px] font-medium text-[#33404F] sm:text-[17px]">
                <Building2 size={18} className="shrink-0 text-[#6E7785]" />
                <span className="break-words">{item.organization?.name || 'Organisation not listed'}</span>
                {item.organization?.is_verified && (
                  <span className="inline-flex items-center gap-1 text-[13px] font-semibold text-[#12735F]">
                    <CheckCircle2 size={15} />Verified
                  </span>
                )}
              </p>
              {heroMeta.length > 0 && (
                <div className="mt-5 flex flex-wrap gap-2.5">
                  {heroMeta.map((meta) => {
                    const Icon = meta.icon;
                    return (
                      <span
                        key={meta.text}
                        className={`inline-flex max-w-full items-center gap-2 rounded-xl border px-3.5 py-2 text-[14px] font-medium ${
                          meta.urgent
                            ? 'border-[#F3C7C1] bg-[#FFF5F4] text-[#9B2C20]'
                            : 'border-[#E8E5DF] bg-[#FAF9F7] text-[#3A4656]'
                        }`}
                      >
                        <Icon size={16} className={`shrink-0 ${meta.urgent ? 'text-[#B42318]' : 'text-[#1F9C86]'}`} />
                        <span className="break-words">{meta.text}</span>
                        {meta.hint && <span className="shrink-0 text-[12px] font-semibold opacity-80">· {meta.hint}</span>}
                      </span>
                    );
                  })}
                </div>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-3 lg:flex-col lg:items-end">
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
          <div className={isPreview ? 'hidden' : 'mt-8 flex flex-wrap items-center gap-3 border-t border-[#E8E5DF] pt-6'}>
            {!isAuthenticated && (
              <Link
                to="/login"
                state={{ from: { pathname: item.url } }}
                className="career-btn career-btn-primary !px-5 !py-2.5 !text-[14px]"
              >
                Sign in to save, match and apply
              </Link>
            )}
            {isAuthenticated && !isCandidate && !isPreview && (
              <p className="w-full rounded-xl bg-[#F1EFEB] px-4 py-3 text-[14px] leading-6 text-[#5D6B7E]">
                Matching, documents and applications are available to candidate accounts.
              </p>
            )}
            {isCandidate && application && (
              <Link to={`/career/applications/${kind}/${application.id}`} className="career-btn career-btn-primary !px-5 !py-2.5 !text-[14px]">
                Open application · {APPLICATION_STATUS_LABELS[application.status] || application.status}
              </Link>
            )}
            {isCandidate && !application && (
              <button type="button" className="career-btn career-btn-primary !px-5 !py-2.5 !text-[14px]" onClick={prepare} disabled={busy === 'prepare'}>
                <PenLine size={17} />{busy === 'prepare' ? 'Preparing…' : 'Prepare my application'}
              </button>
            )}
            {isCandidate && canApply && !isExternal && (
              <button type="button" className="career-btn career-btn-teal !px-5 !py-2.5 !text-[14px]" onClick={submit} disabled={busy === 'submit'}>
                <Send size={17} />{busy === 'submit' ? 'Submitting…' : 'Submit application'}
              </button>
            )}
            {!isPreview && isExternal && applyUrl && (
              <a href={applyUrl} target="_blank" rel="noopener noreferrer" className="career-btn career-btn-teal !px-5 !py-2.5 !text-[14px]" onClick={trackExternalClick}>
                Apply on Official Website<ArrowUpRight size={17} /><span className="sr-only"> (opens in a new tab)</span>
              </a>
            )}
            {!isPreview && isExternal && !applyUrl && item.apply?.email && (
              <a href={`mailto:${encodeURIComponent(item.apply.email)}`} className="career-btn career-btn-teal !px-5 !py-2.5 !text-[14px]">
                Apply by email<Send size={17} />
              </a>
            )}
            {isCandidate && isExternal && (
              <button type="button" className="career-btn career-btn-outline !px-5 !py-2.5 !text-[14px]" onClick={() => { setExternalConfirmed(false); setModal('external'); }}>
                I applied — record it
              </button>
            )}
            {isCandidate && (
              <button
                type="button"
                className="career-btn career-btn-outline !px-5 !py-2.5 !text-[14px]"
                onClick={() => navigate('/career/agent', { state: { opportunity: { kind, ref_id: refId, title: item.title }, prompt: `Why is ${item.title} a good fit for me, and what should I improve?` } })}
              >
                <MessageSquareText size={17} />Ask the agent
              </button>
            )}
          </div>
          {!isPreview && isExternal && (
            <p className="mt-5 rounded-xl bg-[#FDEEE2] px-4 py-3.5 text-[14px] leading-6 text-[#8A4A16]">
              Opening the official website does not submit an application, and AfriTech Bridge cannot confirm receipt.
              Only you can record that you applied — that record is always labelled self-reported.
            </p>
          )}
        </div>
      </header>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-6">
          <section className="career-card p-6 sm:p-8">
            <SectionHeading>About this opportunity</SectionHeading>
            {item.summary && (
              <p className="mt-5 text-[17px] font-medium leading-8 text-[#2D3847]">{item.summary}</p>
            )}
            {paragraphs.length > 0 ? (
              <div className={`${item.summary ? 'mt-4' : 'mt-5'} career-prose`}>
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {item.description}
                </ReactMarkdown>
              </div>
            ) : !item.summary && (
              <p className="mt-5 text-[15px] leading-7 text-[#5D6B7E]">No description was provided for this opportunity.</p>
            )}
          </section>

          <section className="career-card p-6 sm:p-8">
            <SectionHeading>Skills &amp; requirements</SectionHeading>
            {hasRequirements ? (
              <>
                {hasSkills && (
                  <div className={`mt-6 grid items-start gap-4 sm:gap-5 ${hasBothSkillGroups ? 'sm:grid-cols-2' : ''}`}>
                    <SkillGroup title="Required skills" skills={requiredSkills} tone="required" />
                    <SkillGroup title="Preferred skills" skills={preferredSkills} tone="preferred" />
                  </div>
                )}
                {requirementItems.length > 0 && (
                  <div className={hasSkills ? 'mt-8' : 'mt-6'}>
                    <h3 className="text-[13px] font-semibold uppercase tracking-[0.1em] text-[#5D6B7E]">Requirements</h3>
                    <FactGrid items={requirementItems} className="mt-3" />
                  </div>
                )}
              </>
            ) : (
              <p className="mt-5 text-[15px] leading-7 text-[#5D6B7E]">
                No specific skills or requirements were listed for this opportunity.
              </p>
            )}
          </section>

          {detailGridItems.length > 0 && (
            <section className="career-card p-6 sm:p-8">
              <SectionHeading>{item.opportunity_type_label} details</SectionHeading>
              <FactGrid items={detailGridItems} className="mt-6" />
            </section>
          )}

          {!isPreview && (match ? <MatchBreakdown match={match} /> : !isAuthenticated && (
            <section className="career-card p-6 text-[15px] leading-7 text-[#5D6B7E]">
              Sign in with a candidate account to see your personalised, explainable match for this opportunity.
            </section>
          ))}
        </div>

        <aside className="space-y-5 lg:sticky lg:top-24 lg:self-start">
          {isCandidate && (
            <section className="career-card p-5 sm:p-6">
              <h2 className="career-display text-[20px] leading-tight text-[#0B1C3A]">Application checklist</h2>
              <ul className="mt-4 space-y-3.5 text-[15px] leading-6">
                <li className="flex items-center justify-between gap-3">
                  <span className="text-[#33404F]">Tailored CV</span>
                  <span className={`career-chip !px-3 !py-1 !text-[13px] ${approvedCv ? 'career-chip-teal' : ''}`}>{approvedCv ? 'Approved' : documents.some((d) => d.document_type === 'cv') ? 'Draft' : 'Missing'}</span>
                </li>
                <li className="flex items-center justify-between gap-3">
                  <span className="text-[#33404F]">Cover letter</span>
                  <span className={`career-chip !px-3 !py-1 !text-[13px] ${approvedLetter ? 'career-chip-teal' : ''}`}>{approvedLetter ? 'Approved' : documents.some((d) => d.document_type === 'cover_letter') ? 'Draft' : 'Missing'}</span>
                </li>
                <li className="flex items-center justify-between gap-3">
                  <span className="text-[#33404F]">Application record</span>
                  <span className="career-chip !px-3 !py-1 !text-[13px]">{application ? APPLICATION_STATUS_LABELS[application.status] : 'Not started'}</span>
                </li>
              </ul>
              <div className="mt-5 space-y-2.5">
                <button type="button" className="career-btn career-btn-outline career-btn-sm w-full !py-2.5 !text-[14px]" onClick={() => generate('cv')} disabled={Boolean(busy)}>
                  <FileText size={15} />{busy === 'cv' ? 'Drafting…' : 'Draft tailored CV'}
                </button>
                <button type="button" className="career-btn career-btn-outline career-btn-sm w-full !py-2.5 !text-[14px]" onClick={() => generate('cover_letter')} disabled={Boolean(busy)}>
                  <FileText size={15} />{busy === 'cover_letter' ? 'Drafting…' : 'Draft cover letter'}
                </button>
              </div>
              <p className="mt-3 text-[13px] leading-6 text-[#6E7785]">Documents are generated only from facts in your profile. Drafts are never submitted.</p>

              <div className="mt-5 border-t border-[#E8E5DF] pt-4">
                <p className="text-[13px] font-semibold uppercase tracking-[0.1em] text-[#5D6B7E]">Resume Intelligence</p>
                <div className="mt-3 space-y-2.5">
                  <Link
                    to={`/career/resume-intelligence/match/new?opportunity=${encodeURIComponent(kind)}&opportunity_ref=${refId}&title=${encodeURIComponent(item.title || '')}`}
                    className="career-btn career-btn-outline career-btn-sm w-full !py-2.5 !text-[14px]"
                  >
                    <ScanSearch size={15} />Match my CV to this role
                  </Link>
                  <Link
                    to={`/career/resume-intelligence/optimize/new?opportunity=${encodeURIComponent(kind)}&opportunity_ref=${refId}&title=${encodeURIComponent(item.title || '')}`}
                    className="career-btn career-btn-outline career-btn-sm w-full !py-2.5 !text-[14px]"
                  >
                    <Wand2 size={15} />Optimize my CV for this role
                  </Link>
                  <Link
                    to={`/career/resume-intelligence/cover-letter/new?opportunity=${encodeURIComponent(kind)}&opportunity_ref=${refId}&title=${encodeURIComponent(item.title || '')}`}
                    className="career-btn career-btn-outline career-btn-sm w-full !py-2.5 !text-[14px]"
                  >
                    <Mail size={15} />Cover letter for this role
                  </Link>
                </div>
                <p className="mt-3 text-[13px] leading-6 text-[#6E7785]">The listing is saved as a job description snapshot. Scores are TalentSphere estimates, not employer ATS results.</p>
              </div>
            </section>
          )}

          <section className="career-card p-5 sm:p-6">
            <h2 className="career-display text-[20px] leading-tight text-[#0B1C3A]">How to apply</h2>
            <div className="mt-4 [&_.career-chip]:!px-3 [&_.career-chip]:!py-1 [&_.career-chip]:!text-[13px]">
              <ApplyModeBadge item={item} />
            </div>
            {item.apply?.instructions ? (
              <p className="mt-4 whitespace-pre-line break-words text-[15px] leading-7 text-[#33404F]">{item.apply.instructions}</p>
            ) : (
              <p className="mt-4 text-[15px] leading-7 text-[#5D6B7E]">
                {isExternal
                  ? 'Follow the instructions on the official website. No application is sent through AfriTech Bridge.'
                  : 'Complete the application through AfriTech Bridge. Nothing is sent before you submit it.'}
              </p>
            )}
            {!isPreview && applyUrl && (
              <a href={applyUrl} target="_blank" rel="noopener noreferrer" className="mt-4 inline-flex items-center gap-1.5 break-all text-[15px] font-semibold text-[#146B5C] hover:underline">
                Official application page <ExternalLink size={15} className="shrink-0" />
              </a>
            )}
            {item.apply?.email && (
              <p className="mt-3 break-words text-[15px] leading-7 text-[#5D6B7E]">Application email: {item.apply.email}</p>
            )}
            {!isPreview && !isExternal && !item.apply?.url && !item.apply?.email && (
              <p className="mt-3 text-[13px] leading-6 text-[#6E7785]">Use the application actions above to prepare and submit.</p>
            )}
          </section>

          <section className="career-card p-5 sm:p-6">
            <h2 className="career-display text-[20px] leading-tight text-[#0B1C3A]">Source &amp; trust</h2>
            <div className="mt-4 space-y-2.5 text-[15px] leading-7">
              <div className="flex items-start justify-between gap-4">
                <span className="text-[#6E7785]">Source</span>
                <span className="text-right font-medium text-[#1D2939]">{item.source?.name || 'AfriTech Bridge'}</span>
              </div>
              <div className="flex items-center justify-between gap-4">
                <span className="text-[#6E7785]">External listing</span>
                <span className="font-medium text-[#1D2939]">{item.source?.is_external ? 'Yes' : 'No'}</span>
              </div>
              <div className="flex items-center justify-between gap-4">
                <span className="text-[#6E7785]">Verified source</span>
                <span className="font-medium text-[#1D2939]">{item.source?.verified ? 'Yes' : 'Not verified'}</span>
              </div>
              {sourceUrl && (
                <a href={sourceUrl} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 pt-1 text-[15px] font-semibold text-[#146B5C] hover:underline">
                  View original posting <ArrowUpRight size={15} />
                </a>
              )}
              {sourceUrl && (
                <p className="text-[13px] leading-6 text-[#6E7785]">
                  This is where the listing was found; it is not necessarily the application page.
                </p>
              )}
            </div>
            {!isPreview && (
              <button type="button" className="career-btn career-btn-ghost career-btn-sm mt-4 !px-0 !py-2 !text-[14px] text-[#B42318]" onClick={() => setModal('report')}>
                <Flag size={15} />Report this opportunity
              </button>
            )}
          </section>
        </aside>
      </div>

      <Modal open={modal === 'external'} onClose={() => setModal(null)} title="Record an external application">
        <form onSubmit={recordExternal} className="space-y-4">
          <p className="text-[15px] leading-7 text-[#5D6B7E]">
            This records <strong>your own statement</strong> that you applied. Opening the official website is not counted as an
            application, and this record does not verify that the provider received it or notify the employer.
          </p>
          {applyUrl && (
            <a href={applyUrl} target="_blank" rel="noopener noreferrer" className="career-btn career-btn-outline w-full justify-center">
              Open official website <ArrowUpRight size={15} /><span className="sr-only"> (opens in a new tab)</span>
            </a>
          )}
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-[#E3E1DC] bg-white px-4 py-3 text-[15px] leading-6 text-[#33404F]">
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
