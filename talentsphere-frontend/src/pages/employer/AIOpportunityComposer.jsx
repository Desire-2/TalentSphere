/* AI-assisted opportunity composer.
 *
 * Design rules that shape this component:
 *  - Pasted text / source URL are INPUTS, never instructions. The backend treats
 *    them as untrusted and never fetches the URL.
 *  - Nothing is published automatically. Extracted values are held as suggestions
 *    until a person explicitly applies them to the form and reviews each section.
 *  - Manual edits win: applying a suggestion skips fields the user typed unless
 *    they explicitly ask to replace their edits.
 *  - Every field carries its origin (AI / manual), whether it was edited, and
 *    whether it has been approved for creation.
 */

import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  Check,
  CheckCircle2,
  ChevronDown,
  Eye,
  FileText,
  Link2,
  Loader2,
  RefreshCw,
  Save,
  Send,
  ShieldCheck,
  Sparkles,
  Wand2,
  X,
} from 'lucide-react';
import { toast } from 'sonner';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { careerApi, OPPORTUNITY_TYPE_LABELS } from '../../services/career';

/* ------------------------------------------------------------------ */
/* Helpers                                                             */
/* ------------------------------------------------------------------ */

const clone = (value) => JSON.parse(JSON.stringify(value ?? null));

function getPath(obj, path) {
  return String(path).split('.').reduce((acc, key) => (acc == null ? acc : acc[key]), obj);
}

function setPath(obj, path, value) {
  const next = clone(obj) || {};
  const keys = String(path).split('.');
  let cursor = next;
  keys.forEach((key, index) => {
    if (index === keys.length - 1) {
      cursor[key] = value;
    } else {
      if (cursor[key] == null || typeof cursor[key] !== 'object') cursor[key] = {};
      cursor = cursor[key];
    }
  });
  return next;
}

/* Manual edits are tracked as a Set of form paths. Read them through this so a
   stray non-Set value degrades to "no edits" instead of crashing the composer. */
const editedPaths = (value) => (value instanceof Set ? value : new Set(value || []));

const text = (value) => (value == null ? '' : String(value));
const isEmpty = (value) => value == null || value === '' || (Array.isArray(value) && value.length === 0);

const EMPTY_FORM = {
  opportunity_type: '',
  title: '',
  summary: '',
  description: '',
  location_type: '',
  city: '',
  country: '',
  employment_type: '',
  experience_level: '',
  apply: { mode: 'internal', url: '', email: '', instructions: '' },
  compensation: { min: '', max: '', currency: 'USD', period: 'yearly' },
  deadline: '',
  required_skills: [],
  preferred_skills: [],
  education_requirement: '',
  years_experience_min: '',
  details: {},
};

const LOCATION_OPTIONS = [
  { value: '', label: 'Select location type' },
  { value: 'on-site', label: 'On-site' },
  { value: 'remote', label: 'Remote' },
  { value: 'hybrid', label: 'Hybrid' },
];
const APPLY_OPTIONS = [
  { value: 'internal', label: 'Internal application' },
  { value: 'external', label: 'Apply on official website' },
  { value: 'email', label: 'Apply by email' },
];
const EXPERIENCE_OPTIONS = [
  { value: '', label: 'Select level' },
  { value: 'entry', label: 'Entry' },
  { value: 'mid', label: 'Mid' },
  { value: 'senior', label: 'Senior' },
  { value: 'lead', label: 'Lead' },
  { value: 'executive', label: 'Executive' },
];
// These category fields live on the parent record and are already rendered in
// the Classification / Compensation sections; do not show them twice. The
// check is done on the resolved form path so `application_deadline`
// (path: deadline) cannot duplicate the deadline input either.
const SHARED_CATEGORY_FIELDS = new Set(['employment_type', 'experience_level', 'deadline', 'application_deadline']);

const EMPLOYMENT_OPTIONS = [
  { value: '', label: 'Select employment type' },
  { value: 'full-time', label: 'Full-time' },
  { value: 'part-time', label: 'Part-time' },
  { value: 'contract', label: 'Contract' },
  { value: 'internship', label: 'Internship' },
  { value: 'freelance', label: 'Freelance' },
  { value: 'temporary', label: 'Temporary' },
];

// Server-side defaults for the two shared classification fields, so selecting
// a category never leaves a required field blank (the backend applies the
// same defaults, this just keeps the form honest before saving).
const DEFAULT_EMPLOYMENT_BY_TYPE = {
  full_time_job: 'full-time',
  part_time_job: 'part-time',
  remote_job: 'full-time',
  contract_job: 'contract',
  temporary_job: 'temporary',
  internship: 'internship',
  graduate_program: 'full-time',
  freelance: 'freelance',
};

const SCHOLARSHIP_KIND = 'scholarship';

const ALLOWED_SOURCE_EXTENSIONS = ['.pdf', '.docx', '.png', '.jpg', '.jpeg', '.tif', '.tiff', '.webp', '.bmp'];
const MAX_SOURCE_FILE_BYTES = 10 * 1024 * 1024;

/* Sections may be re-extracted from the source; these paths belong to the
   shared record rather than to a category, so re-reading them adds nothing. */
const REGENERATABLE_PATHS = new Set([
  'deadline', 'application_deadline',
  'compensation.min', 'compensation.max',
  'apply.url', 'apply.email', 'apply.instructions',
  'required_skills', 'preferred_skills', 'education_requirement', 'years_experience_min',
]);

const isRegeneratable = (path) => path.startsWith('details.') || REGENERATABLE_PATHS.has(path);

const STATIC_GROUPS = [
  {
    id: 'classification',
    title: 'Category',
    hint: 'Confirm the opportunity type and, for jobs, the employment details',
    paths: ['opportunity_type', 'employment_type', 'experience_level'],
  },
  { id: 'basics', title: 'Basics', hint: 'Title, summary and full description', paths: ['title', 'summary', 'description'] },
  { id: 'location', title: 'Location', hint: 'Where the opportunity is based', paths: ['location_type', 'city', 'country'] },
  {
    id: 'application',
    title: 'Application method',
    hint: 'Internal, external website or email — kept separate from the source URL',
    paths: ['apply.mode', 'apply.url', 'apply.email', 'apply.instructions'],
  },
  {
    id: 'compensation',
    title: 'Compensation & deadline',
    hint: 'Pay is optional and shown only if you provide it',
    paths: ['compensation.min', 'compensation.max', 'compensation.currency', 'compensation.period', 'deadline'],
  },
  {
    id: 'requirements',
    title: 'Skills & requirements',
    hint: 'What candidates need',
    paths: ['required_skills', 'preferred_skills', 'education_requirement', 'years_experience_min'],
  },
];

/* The shared sections differ by kind: scholarships carry no employment
 * classification or skills block — their eligibility lives in the category
 * fields instead. */
function buildStaticGroups(kind) {
  const groups = STATIC_GROUPS.map((group) => ({ ...group, paths: [...group.paths] }));
  if (kind !== SCHOLARSHIP_KIND) return groups;
  const classification = groups.find((group) => group.id === 'classification');
  classification.paths = ['opportunity_type'];
  classification.hint = 'Confirm this opportunity is a scholarship';
  const compensation = groups.find((group) => group.id === 'compensation');
  compensation.title = 'Funding & deadline';
  compensation.hint = 'The award amount is optional; the application deadline is required';
  return groups.filter((group) => group.id !== 'requirements');
}

const FIELD_LABELS = {
  opportunity_type: 'Opportunity type',
  employment_type: 'Employment type',
  experience_level: 'Experience level',
  title: 'Title',
  summary: 'Short summary',
  description: 'Full description',
  location_type: 'Location type',
  city: 'City',
  country: 'Country',
  'apply.mode': 'Application method',
  'apply.url': 'Official application URL',
  'apply.email': 'Application email',
  'apply.instructions': 'Application instructions',
  'compensation.min': 'Minimum amount',
  'compensation.max': 'Maximum amount',
  'compensation.currency': 'Currency',
  'compensation.period': 'Period',
  deadline: 'Application deadline',
  required_skills: 'Required skills',
  preferred_skills: 'Preferred skills',
  education_requirement: 'Education requirement',
  years_experience_min: 'Minimum years of experience',
};

/* Map a form path to the matching value in the AI draft. */
function suggestionValue(draft, path) {
  if (!draft) return undefined;
  if (path.startsWith('apply.')) {
    const key = path.split('.')[1];
    return draft.application?.[key];
  }
  if (path.startsWith('compensation.')) {
    const key = path.split('.')[1];
    return draft.compensation?.[key];
  }
  if (path.startsWith('details.')) {
    const key = path.slice('details.'.length);
    const nested = draft.details?.[key];
    // Some models still emit category keys at the top level; accept both.
    return nested !== undefined && nested !== null ? nested : draft[key];
  }
  if (path === 'deadline') return draft.deadline ?? draft.application_deadline;
  return draft[path];
}

function normalise(path, value) {
  if (Array.isArray(value)) return value.filter((v) => v != null && String(v).trim()).map((v) => String(v).trim());
  if (path === 'required_skills' || path === 'preferred_skills') {
    if (typeof value === 'string') return value.split(',').map((v) => v.trim()).filter(Boolean);
    return [];
  }
  if (typeof value === 'number') return value;
  return text(value);
}

/* ------------------------------------------------------------------ */
/* Small building blocks                                               */
/* ------------------------------------------------------------------ */

function ProvenanceBadge({ meta }) {
  const confidence = meta?.confidence ? ` · ${meta.confidence} confidence` : '';
  if (!meta || meta.source !== 'ai') {
    if (meta?.edited) return <span className="career-chip career-chip-navy">Edited</span>;
    return <span className="career-chip career-chip-outline">Not set</span>;
  }
  if (meta.edited) return <span className="career-chip career-chip-navy" title={`AI suggestion${confidence}`}>AI · edited</span>;
  if (meta.approved) return <span className="career-chip career-chip-teal" title={`AI suggestion${confidence}`}>AI · approved</span>;
  return <span className="career-chip career-chip-orange" title={`AI suggestion${confidence}`}>AI · review{confidence}</span>;
}

const BOOLEAN_OPTIONS = [
  { value: '', label: 'Not specified' },
  { value: 'true', label: 'Yes' },
  { value: 'false', label: 'No' },
];

const TEXTAREA_TYPES = new Set(['textarea', 'long_text']);
const TAG_TYPES = new Set(['tags', 'multi_select']);

function Field({
  path,
  label,
  value,
  meta,
  onChange,
  type = 'text',
  options,
  placeholder,
  help,
  required = false,
  min,
  max,
  step,
  actions = null,
}) {
  const id = `field-${path.replace(/\./g, '-')}`;
  const isBoolean = type === 'boolean';
  const resolvedOptions = isBoolean ? BOOLEAN_OPTIONS : options;
  const common = {
    id,
    className: 'career-input',
    value: Array.isArray(value)
      ? value.join(', ')
      : isBoolean
        ? (value === true ? 'true' : value === false ? 'false' : '')
        : text(value),
    placeholder,
    onChange: (event) => {
      const raw = event.target.value;
      if (isBoolean) {
        onChange(path, raw === '' ? '' : raw === 'true');
        return;
      }
      if (TAG_TYPES.has(type)) {
        onChange(path, raw.split(',').map((v) => v.trim()).filter(Boolean));
        return;
      }
      if (type === 'number' || type === 'currency') {
        onChange(path, raw === '' ? '' : Number(raw));
        return;
      }
      onChange(path, raw);
    },
  };

  const labelNode = (
    <label htmlFor={id} className="career-label !mb-0">
      {label}
      {required && <span className="text-[#F07C2E] ml-0.5" aria-hidden="true">*</span>}
      {required && <span className="sr-only"> (required)</span>}
    </label>
  );

  let control;
  if (TEXTAREA_TYPES.has(type)) {
    control = <textarea {...common} className="career-textarea" rows={path === 'description' ? 7 : 4} />;
  } else if (type === 'select' || isBoolean) {
    control = (
      <select {...common} className="career-select">
        {(resolvedOptions || []).map((option) => (
          <option key={option.value} value={option.value}>{option.label}</option>
        ))}
      </select>
    );
  } else {
    const inputType = type === 'date' ? 'date'
      : type === 'url' ? 'url'
        : type === 'email' ? 'email'
          : type === 'number' || type === 'currency' ? 'number' : 'text';
    control = (
      <input
        {...common}
        type={inputType}
        min={min}
        max={max}
        step={step ?? (type === 'number' || type === 'currency' ? 'any' : undefined)}
      />
    );
  }

  return (
    <div className="min-w-0">
      <div className="flex items-center justify-between gap-2 mb-1.5">
        {labelNode}
        <div className="flex items-center gap-1.5 shrink-0">
          {actions}
          <ProvenanceBadge meta={meta} />
        </div>
      </div>
      {control}
      {help && <p className="career-help">{help}</p>}
    </div>
  );
}

function inputTypeFor(path, categoryMeta) {
  if (categoryMeta) return categoryMeta.input === 'currency' ? 'number' : categoryMeta.input;
  if (path === 'opportunity_type') return 'select';
  if (['apply.mode', 'location_type', 'employment_type', 'experience_level', 'compensation.period'].includes(path)) return 'select';
  if (path === 'years_experience_min' || (path.startsWith('compensation.') && path !== 'compensation.currency')) return 'number';
  if (path === 'compensation.currency') return 'text';
  if (path.includes('skills')) return 'tags';
  return 'text';
}

function staticOptionsFor(path) {
  if (path === 'apply.mode') return APPLY_OPTIONS;
  if (path === 'location_type') return LOCATION_OPTIONS;
  if (path === 'employment_type') return EMPLOYMENT_OPTIONS;
  if (path === 'experience_level') return EXPERIENCE_OPTIONS;
  if (path === 'compensation.period') {
    return [
      { value: 'yearly', label: 'Yearly' }, { value: 'monthly', label: 'Monthly' },
      { value: 'weekly', label: 'Weekly' }, { value: 'hourly', label: 'Hourly' },
      { value: 'one-time', label: 'One-time' },
    ];
  }
  return [];
}

function FieldRow({
  path,
  form,
  meta,
  draft,
  types,
  fieldByPath,
  requiredPaths,
  onChange,
  onAccept,
  onReject,
}) {
  if (path === 'description' || path === 'apply.instructions' || path === 'details') return null;
  const isType = path === 'opportunity_type';
  const categoryMeta = fieldByPath[path];
  const suggestion = draft ? suggestionValue(draft, path) : undefined;
  const hasSuggestion = suggestion !== undefined && !isEmpty(suggestion);
  const current = getPath(form, path);
  const fieldMeta = meta[path];
  const isAiValue = fieldMeta?.source === 'ai';
  const approved = Boolean(fieldMeta?.approved);

  const actions = draft && hasSuggestion ? (
    <>
      {!approved && (
        <button
          type="button"
          className="career-btn career-btn-sm career-btn-teal !px-2 !py-1"
          title="Apply this suggestion to the field"
          onClick={() => onAccept(path)}
        >
          <Check className="w-3 h-3" /> Accept
        </button>
      )}
      {isAiValue && (
        <button
          type="button"
          className="career-btn career-btn-sm career-btn-outline !px-2 !py-1"
          title="Discard the AI suggestion and keep the field empty"
          onClick={() => onReject(path)}
        >
          <X className="w-3 h-3" /> Reject
        </button>
      )}
    </>
  ) : null;

  return (
    <Field
      path={path}
      label={categoryMeta?.label || FIELD_LABELS[path] || path.replace('details.', '').replace(/_/g, ' ')}
      value={current}
      meta={fieldMeta}
      onChange={onChange}
      type={inputTypeFor(path, categoryMeta)}
      options={categoryMeta?.options
        ? [{ value: '', label: `Select ${categoryMeta.label.toLowerCase()}` }, ...categoryMeta.options.map((value) => ({
          value,
          label: value.replace(/_/g, ' ').replace(/\b\w/g, (char) => char.toUpperCase()),
        }))]
        : isType
          ? [{ value: '', label: 'Select a type' }, ...types.map((t) => ({
            value: t.value,
            label: OPPORTUNITY_TYPE_LABELS[t.value] || t.label,
          }))]
          : staticOptionsFor(path)}
      placeholder={categoryMeta?.placeholder
        || (categoryMeta?.input === 'date_range' ? 'YYYY-MM-DD/YYYY-MM-DD' : undefined)}
      help={categoryMeta?.help
        || (categoryMeta?.input === 'multi_select' && categoryMeta.options?.length
          ? `Separate with commas. Options: ${categoryMeta.options.join(', ')}`
          : undefined)
        || (path === 'apply.url' ? 'Do not put the source article URL here; this is the official application page.' : undefined)}
      required={requiredPaths.has(path)}
      min={categoryMeta?.min}
      max={categoryMeta?.max}
      actions={actions}
    />
  );
}

function ReviewSection({
  group,
  form,
  meta,
  applied,
  manualEdits,
  skipped,
  draft,
  collapsed,
  regenerating,
  requiredPaths,
  types,
  fieldByPath,
  onToggle,
  onApply,
  onApprove,
  onChange,
  onAcceptField,
  onRejectField,
  onAcceptAll,
  onRegenerate,
}) {
  const approvedCount = group.paths.filter((p) => meta[p]?.approved && !isEmpty(getPath(form, p))).length;
  const filledCount = group.paths.filter((p) => !isEmpty(getPath(form, p))).length;
  const edited = editedPaths(manualEdits);
  const hasManualEdits = group.paths.some((p) => edited.has(p));
  const selectedType = types.find((t) => t.value === form.opportunity_type);
  const suggestionCount = draft
    ? group.paths.filter((p) => !isEmpty(suggestionValue(draft, p)) && !meta[p]?.approved).length
    : 0;
  // A section can be re-extracted when it contains at least one field the
  // extraction service knows how to read (shared record columns such as the
  // title or location are not category fields).
  const canRegenerate = Boolean(draft && !regenerating && group.paths.some(isRegeneratable));

  return (
    <section className="career-card p-5 career-fade-in" aria-labelledby={`group-${group.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
        <div className="min-w-0 flex-1">
          <button
            type="button"
            className="flex items-center gap-2 text-left"
            onClick={() => onToggle(group.id)}
            aria-expanded={!collapsed}
            aria-controls={`group-body-${group.id}`}
          >
            <ChevronDown
              className={`w-4 h-4 shrink-0 text-[#5D6370] transition-transform ${collapsed ? '-rotate-90' : ''}`}
            />
            <h3 id={`group-${group.id}`} className="career-display text-lg font-semibold">{group.title}</h3>
          </button>
          <p className="career-help !mt-1 !ml-6">{group.hint}</p>
        </div>
        {!collapsed && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-[#5D6370]">{filledCount}/{group.paths.length} filled · {approvedCount} approved</span>
            {draft && suggestionCount > 0 && (
              <button type="button" className="career-btn career-btn-sm career-btn-teal" onClick={() => onAcceptAll(group)}>
                <Check className="w-3.5 h-3.5" /> Accept {suggestionCount}
              </button>
            )}
            <button
              type="button"
              className="career-btn career-btn-sm career-btn-outline"
              disabled={!draft}
              title={draft ? 'Re-read the source for just this section' : 'Extract a draft first'}
              onClick={() => onApply(group)}
            >
              <Wand2 className="w-3.5 h-3.5" /> Apply AI
            </button>
            <button
              type="button"
              className="career-btn career-btn-sm career-btn-outline"
              disabled={!canRegenerate}
              title={canRegenerate ? 'Ask the AI to re-extract only these fields' : 'Extract a draft first'}
              onClick={() => onRegenerate(group)}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${regenerating ? 'animate-spin' : ''}`} /> Re-extract
            </button>
            <button
              type="button"
              className="career-btn career-btn-sm career-btn-teal"
              disabled={filledCount === 0 || approvedCount === group.paths.filter((p) => !isEmpty(getPath(form, p))).length}
              onClick={() => onApprove(group)}
            >
              <Check className="w-3.5 h-3.5" /> Approve section
            </button>
          </div>
        )}
      </div>

      <div id={`group-body-${group.id}`} className={collapsed ? 'hidden' : ''}>
        {skipped > 0 && (
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#F1D9BE] bg-[#FDF6EC] px-3 py-2 text-sm text-[#8A4E12]">
            <span>Kept {skipped} of your manual edit{skipped > 1 ? 's' : ''} in this section.</span>
            <button type="button" className="underline font-medium" onClick={() => onApply(group, true)}>
              Replace my edits
            </button>
          </div>
        )}
        {applied && hasManualEdits && skipped === 0 && (
          <p className="mb-4 text-xs text-[#5D6370]">Your manual edits in this section were preserved.</p>
        )}

        <div className="grid gap-4 md:grid-cols-2">
          {group.paths.map((path) => (
            <FieldRow
              key={path}
              path={path}
              form={form}
              meta={meta}
              draft={draft}
              types={types}
              fieldByPath={fieldByPath}
              requiredPaths={requiredPaths}
              onChange={onChange}
              onAccept={onAcceptField}
              onReject={onRejectField}
            />
          ))}
          {group.paths.includes('description') && (
            <div className="md:col-span-2">
              <Field
                path="description"
                label="Full description"
                value={form.description}
                meta={meta.description}
                onChange={onChange}
                type="textarea"
                required
                placeholder="Paste the full, accurate description… (Markdown supported: **bold**, *italic*, # headings, - lists, [links](url), etc.)"
                help="Supports Markdown formatting: **bold**, *italic*, # headings, - lists, [links](url), > quotes, `code`, and more."
                actions={draft && !isEmpty(suggestionValue(draft, 'description')) && !meta.description?.approved ? (
                  <button
                    type="button"
                    className="career-btn career-btn-sm career-btn-teal !px-2 !py-1"
                    onClick={() => onAcceptField('description')}
                  >
                    <Check className="w-3 h-3" /> Accept
                  </button>
                ) : null}
              />
            </div>
          )}
          {group.paths.includes('apply.instructions') && (
            <div className="md:col-span-2">
              <Field
                path="apply.instructions"
                label="Application instructions"
                value={getPath(form, 'apply.instructions')}
                meta={meta['apply.instructions']}
                onChange={onChange}
                type="textarea"
                placeholder="Explain exactly how a candidate should apply… (Markdown supported)"
                help="Supports Markdown: **bold**, *italic*, # headings, - lists, [links](url), etc."
              />
            </div>
          )}
        </div>

        {selectedType?.fields?.length > 0 && (
          <p className="career-help !mt-4">
            Required for {selectedType.label}: {selectedType.fields.join(', ')}.
            {selectedType.optional_fields?.length > 0
              ? ` ${selectedType.optional_fields.length} more field${selectedType.optional_fields.length > 1 ? 's' : ''} are optional.`
              : ''}
          </p>
        )}
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Page                                                                */
/* ------------------------------------------------------------------ */

function usePathEditId() {
  try {
    const params = window.location.pathname.match(/\/opportunities\/edit\/(\d+)/);
    return params ? params[1] : null;
  } catch {
    return null;
  }
}

export default function AIOpportunityComposer() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const pathId = usePathEditId();
  const opportunityId = searchParams.get('id') || pathId;
  const isEditMode = Boolean(opportunityId);
  const [kind, setKind] = useState(searchParams.get('kind') === SCHOLARSHIP_KIND ? SCHOLARSHIP_KIND : 'job');
  const [sourceText, setSourceText] = useState('');
  const [sourceUrl, setSourceUrl] = useState('');
  const [fetchUrl, setFetchUrl] = useState('');
  const [documentFile, setDocumentFile] = useState(null);
  const [sourceType, setSourceType] = useState('');
  const [extraction, setExtraction] = useState(null);
  const [draft, setDraft] = useState(null);
  const [types, setTypes] = useState([]);
  const [fieldMeta, setFieldMeta] = useState({});
  const [form, setForm] = useState(clone(EMPTY_FORM));
  const [meta, setMeta] = useState({});
  const [manualEdits, setManualEdits] = useState(() => new Set());
  const [appliedGroups, setAppliedGroups] = useState(() => new Set());
  const [skippedByGroup, setSkippedByGroup] = useState({});
  const [collapsedByGroup, setCollapsedByGroup] = useState({});
  const [extracting, setExtracting] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState(false);
  const [error, setError] = useState('');
  const [loadingExisting, setLoadingExisting] = useState(false);

  const fieldByPath = useMemo(() => Object.fromEntries(
    Object.entries(fieldMeta).map(([key, meta]) => [
      meta.path || `details.${key}`,
      { key, ...meta },
    ]),
  ), [fieldMeta]);

  const categoryFields = useMemo(() => {
    // Before the reviewer applies the type suggestion, still show the fields
    // that belong to the suggested category so they can inspect what is needed.
    const suggestedType = isEditMode ? null : draft?.opportunity_type;
    const activeType = form.opportunity_type || suggestedType;
    return types.find((t) => t.value === activeType)?.fields || [];
  }, [types, form.opportunity_type, draft?.opportunity_type, isEditMode]);

  const groups = useMemo(() => {
    const base = buildStaticGroups(kind);
    const selected = types.find((t) => t.value === (form.opportunity_type || (!isEditMode ? draft?.opportunity_type : null)));
    const pathFor = (field) => fieldMeta[field]?.path || `details.${field}`;
    const requiredFields = (selected?.fields || []).filter((field) => !SHARED_CATEGORY_FIELDS.has(field));
    const optionalFields = (selected?.optional_fields || []).filter((field) => !SHARED_CATEGORY_FIELDS.has(field));
    if (requiredFields.length) {
      base.push({
        id: 'details',
        title: `${selected.label} details`,
        hint: form.opportunity_type
          ? `Required fields for ${selected.label}`
          : `AI suggests ${selected.label}. Apply the Category section to edit these fields.`,
        suggested: !form.opportunity_type,
        paths: requiredFields.map(pathFor),
      });
    }
    if (optionalFields.length) {
      // Progressive disclosure: optional fields for the chosen category are
      // available but collapsed until the reviewer opens them.
      base.push({
        id: 'optional',
        title: 'Optional details',
        hint: `Extra ${selected?.label || 'category'} fields — fill only what you can verify`,
        optional: true,
        paths: optionalFields.map(pathFor),
      });
    }
    return base;
  }, [kind, types, fieldMeta, form.opportunity_type, draft?.opportunity_type, isEditMode]);

  const requiredPaths = useMemo(() => {
    const selected = types.find((t) => t.value === (form.opportunity_type || (!isEditMode ? draft?.opportunity_type : null)));
    const paths = new Set(['opportunity_type', 'title', 'description']);
    (selected?.fields || []).forEach((field) => {
      paths.add(fieldMeta[field]?.path || `details.${field}`);
    });
    return paths;
  }, [types, fieldMeta, form.opportunity_type, draft?.opportunity_type, isEditMode]);

  const allPaths = useMemo(() => groups.flatMap((g) => g.paths), [groups]);
  const missingCore = ['opportunity_type', 'title', 'description'].filter((p) => isEmpty(getPath(form, p)));
  const missingDetails = categoryFields
    .map((field) => fieldMeta[field]?.path || `details.${field}`)
    .filter((path) => isEmpty(getPath(form, path)));
  const unapproved = allPaths.filter((p) => !isEmpty(getPath(form, p)) && !meta[p]?.approved);
  const readyToPublish = missingCore.length === 0 && missingDetails.length === 0;

  useEffect(() => {
    careerApi.getTypes()
      .then((data) => {
        setTypes(Array.isArray(data?.types) ? data.types : []);
        setFieldMeta(data?.field_metadata || {});
      })
      .catch(() => toast.error('Could not load opportunity categories. You can still review the draft.'));
  }, []);

  // Selecting the scholarship category switches the whole composer to the
  // scholarship kind (own persistence model, no employment fields).
  useEffect(() => {
    if (form.opportunity_type === SCHOLARSHIP_KIND && kind !== SCHOLARSHIP_KIND) {
      setKind(SCHOLARSHIP_KIND);
    }
  }, [form.opportunity_type, kind]);

  useEffect(() => {
    if (!isEditMode || !opportunityId) return;
    setLoadingExisting(true);
    careerApi.getMyOpportunity(opportunityId, kind)
      .then((result) => {
        const item = result?.opportunity;
        if (!item) throw new Error('Opportunity not found.');
        if (item.kind === SCHOLARSHIP_KIND || item.opportunity_type === SCHOLARSHIP_KIND) {
          setKind(SCHOLARSHIP_KIND);
        }
        const details = item.details || {};
        const loadedForm = {
          ...clone(EMPTY_FORM),
          opportunity_type: item.opportunity_type || '',
          title: item.title || '',
          summary: item.summary || '',
          description: item.description || '',
          location_type: item.location?.type || '',
          city: item.location?.city || '',
          country: item.location?.country || '',
          employment_type: item.employment_type || '',
          experience_level: item.requirements?.experience_level || item.experience_level || '',
          apply: {
            mode: item.apply?.mode || 'internal',
            url: item.apply?.url || '',
            email: item.apply?.email || '',
            instructions: item.apply?.instructions || '',
          },
          compensation: {
            min: item.compensation?.min ?? '',
            max: item.compensation?.max ?? '',
            currency: item.compensation?.currency || 'USD',
            period: item.compensation?.period || 'yearly',
          },
          deadline: item.deadline ? String(item.deadline).slice(0, 10) : '',
          required_skills: item.requirements?.skills || [],
          preferred_skills: item.requirements?.preferred_skills || [],
          education_requirement: item.requirements?.education_level || '',
          years_experience_min: item.requirements?.years_experience_min ?? '',
          details: details,
        };
        setForm(loadedForm);
        setSourceUrl(item.source?.url || '');
        const marked = {};
        [
          'opportunity_type', 'title', 'summary', 'description', 'location_type', 'city', 'country',
          'employment_type', 'experience_level', 'apply.mode', 'apply.url', 'apply.email',
          'apply.instructions', 'compensation.min', 'compensation.max', 'compensation.currency',
          'compensation.period', 'deadline', 'required_skills', 'preferred_skills',
          'education_requirement', 'years_experience_min',
        ].forEach((p) => {
          if (!isEmpty(getPath(loadedForm, p))) marked[p] = { source: 'manual', edited: false, approved: true };
        });
        Object.keys(details || {}).forEach((k) => {
          marked[`details.${k}`] = { source: 'manual', edited: false, approved: true };
        });
        setMeta(marked);
        setDraft(null);
        setExtraction(null);
      })
      .catch((err) => {
        toast.error(err?.message || 'Could not load this opportunity.');
        navigate(-1);
      })
      .finally(() => setLoadingExisting(false));
  }, [isEditMode, opportunityId, kind, navigate]);

  const setField = (path, value) => {
    setForm((prev) => setPath(prev, path, value));
    setManualEdits((prev) => new Set(prev).add(path));
    setMeta((prev) => ({
      ...prev,
      [path]: {
        ...(prev[path] || {}),
        source: prev[path]?.source || 'manual',
        edited: true,
        approved: false,
      },
    }));
  };

  const applyGroup = (group, replaceEdits = false) => {
    if (!draft) return;
    const updates = {};
    const nextMeta = {};
    let skipped = 0;
    let applied = 0;
    const edited = editedPaths(manualEdits);
    group.paths.forEach((path) => {
      if (!replaceEdits && edited.has(path)) {
        skipped += 1;
        return;
      }
      const value = suggestionValue(draft, path);
      if (isEmpty(value)) return;
      updates[path] = normalise(path, value);
      const fieldKey = path.split('.').pop();
      const fieldConfidence = draft.field_confidence?.[path]
        || draft.field_confidence?.[fieldKey]
        || (path === 'opportunity_type' ? draft.category_confidence : null);
      nextMeta[path] = {
        source: 'ai',
        edited: edited.has(path) && replaceEdits,
        approved: false,
        ...(fieldConfidence ? { confidence: fieldConfidence } : {}),
      };
      applied += 1;
    });
    if (applied === 0) {
      toast.info('No suggested values to apply in this section.');
      return;
    }
    setForm((prev) => {
      let next = prev;
      Object.entries(updates).forEach(([path, value]) => { next = setPath(next, path, value); });
      return next;
    });
    setMeta((prev) => ({ ...prev, ...nextMeta }));
    setAppliedGroups((prev) => new Set(prev).add(group.id));
    setSkippedByGroup((prev) => ({ ...prev, [group.id]: skipped }));
    toast.success(`Applied ${applied} suggestion${applied > 1 ? 's' : ''}${skipped ? ` · kept ${skipped} of your edits` : ''}.`);
  };

  const approveGroup = (group) => {
    setMeta((prev) => {
      const next = { ...prev };
      group.paths.forEach((path) => {
        if (!isEmpty(getPath(form, path))) next[path] = { ...(next[path] || {}), approved: true };
      });
      return next;
    });
    toast.success(`${group.title} approved for creation.`);
  };

  const toggleGroup = (groupId) => {
    setCollapsedByGroup((prev) => {
      const group = groups.find((g) => g.id === groupId);
      const current = prev[groupId] ?? Boolean(group?.optional);
      return { ...prev, [groupId]: !current };
    });
  };

  const acceptField = (path) => {
    if (!draft) return;
    const value = suggestionValue(draft, path);
    if (isEmpty(value)) {
      toast.info('No suggestion for this field.');
      return;
    }
    setForm((prev) => setPath(prev, path, normalise(path, value)));
    // `Set.prototype.delete` returns a boolean, so the set has to be rebuilt
    // explicitly — returning `delete(...)` directly would store `false`.
    setManualEdits((prev) => {
      const next = new Set(prev);
      next.delete(path);
      return next;
    });
    setMeta((prev) => ({
      ...prev,
      [path]: { ...(prev[path] || {}), source: 'ai', edited: false, approved: true },
    }));
  };

  const rejectField = (path) => {
    // Reset the field to its empty value and drop its provenance; the
    // suggestion stays in the draft so it can be re-applied later.
    setForm((prev) => setPath(prev, path, clone(getPath(EMPTY_FORM, path)) ?? ''));
    setMeta((prev) => {
      const next = { ...prev };
      delete next[path];
      return next;
    });
    toast.info('Suggestion discarded. The field is empty again.');
  };

  const acceptAllInGroup = (group) => {
    const pending = group.paths.filter((path) => !meta[path]?.approved && !isEmpty(suggestionValue(draft, path)));
    if (!pending.length) {
      toast.info('No unapproved suggestions in this section.');
      return;
    }
    pending.forEach((path) => {
      setForm((prev) => setPath(prev, path, normalise(path, suggestionValue(draft, path))));
      setMeta((prev) => ({
        ...prev,
        [path]: { ...(prev[path] || {}), source: 'ai', edited: false, approved: true },
      }));
    });
    toast.success(`Accepted ${pending.length} suggestion${pending.length > 1 ? 's' : ''}.`);
  };

  const handleDocumentChange = (event) => {
    const input = event.target;
    const file = input.files?.[0] || null;
    if (!file) {
      setDocumentFile(null);
      return;
    }
    const name = file.name || '';
    const extension = name.includes('.') ? name.slice(name.lastIndexOf('.')).toLowerCase() : '';
    if (!ALLOWED_SOURCE_EXTENSIONS.includes(extension)) {
      setDocumentFile(null);
      input.value = '';
      setError('Unsupported file format. Use PDF, DOCX, PNG, JPG, JPEG, TIFF, WEBP or BMP.');
      return;
    }
    if (file.size === 0) {
      setDocumentFile(null);
      input.value = '';
      setError('The selected document is empty.');
      return;
    }
    if (file.size > MAX_SOURCE_FILE_BYTES) {
      setDocumentFile(null);
      input.value = '';
      setError('The selected document exceeds the 10 MB limit.');
      return;
    }
    setError('');
    setDocumentFile(file);
  };

  const regenerateSection = async (group) => {
    if (!draft || regenerating) return;
    const focus = group.paths
      .filter(isRegeneratable)
      .map((path) => (path.startsWith('details.') ? path.slice('details.'.length) : path));
    if (!focus.length) {
      toast.info('This section has no re-extractable fields.');
      return;
    }
    if (!sourceText.trim() && !fetchUrl.trim() && !documentFile) {
      toast.error('Add the original text, URL or document again to re-extract this section.');
      return;
    }
    // Keep the category context even before the reviewer has applied the
    // AI-suggested type: otherwise re-extracting category fields loses schema focus.
    const requestedType = form.opportunity_type || draft.opportunity_type || '';
    setError('');
    setRegenerating(true);
    try {
      let payload;
      if (documentFile) {
        payload = new FormData();
        payload.append('document', documentFile);
        if (sourceText.trim()) payload.append('text', sourceText);
        if (fetchUrl.trim()) payload.append('url', fetchUrl);
        if (sourceUrl.trim()) payload.append('source_url', sourceUrl);
        if (requestedType) payload.append('opportunity_type', requestedType);
        payload.append('focus_fields', focus.join(','));
      } else {
        payload = { text: sourceText, url: fetchUrl, source_url: sourceUrl, focus_fields: focus };
        if (requestedType) payload.opportunity_type = requestedType;
      }
      const result = await careerApi.aiDraftOpportunity(payload);
      if (result?.draft) {
        setDraft(result.draft);
        setExtraction(result.extraction || null);
        if (result.extraction?.method === 'fallback') {
          toast.warning('AI was unavailable — this section was re-read with basic rules. Check every value.');
        } else {
          toast.success(`Re-extracted ${focus.length} field${focus.length > 1 ? 's' : ''} from the source.`);
        }
      } else {
        toast.warning('The AI returned nothing new for this section. Your form was not changed.');
      }
    } catch (err) {
      toast.error(err?.message || 'Could not re-extract this section.');
    } finally {
      setRegenerating(false);
    }
  };

  const extract = async () => {
    setError('');
    if (!sourceText.trim() && !fetchUrl.trim() && !documentFile) {
      setError('Add pasted text, a public URL, or a PDF/DOCX/image document to extract from.');
      return;
    }
    setExtracting(true);
    try {
      let payload;
      if (documentFile) {
        payload = new FormData();
        payload.append('document', documentFile);
        if (sourceText.trim()) payload.append('text', sourceText);
        if (fetchUrl.trim()) payload.append('url', fetchUrl);
        if (sourceUrl.trim()) payload.append('source_url', sourceUrl);
        if (sourceType) payload.append('opportunity_type', sourceType);
      } else {
        payload = { text: sourceText, url: fetchUrl, source_url: sourceUrl, opportunity_type: sourceType || undefined };
      }
      const result = await careerApi.aiDraftOpportunity(payload);
      setDraft(result.draft || null);
      setExtraction(result.extraction || null);
      setManualEdits(new Set());
      setAppliedGroups(new Set());
      setSkippedByGroup({});
      if (result.extraction?.method === 'fallback') {
        toast.warning('AI was unavailable — extracted with basic rules. Review every field carefully.');
      } else {
        toast.success('Draft extracted. Review each section before applying it.');
      }
    } catch (err) {
      setError(err.message || 'Could not generate a draft. Please try again.');
    } finally {
      setExtracting(false);
    }
  };

  const buildPayload = (status) => {
    const payload = {
      kind,
      opportunity_type: kind === SCHOLARSHIP_KIND ? SCHOLARSHIP_KIND : form.opportunity_type,
      title: text(form.title).trim(),
      summary: text(form.summary).trim() || null,
      description: text(form.description).trim(),
      location_type: form.location_type || null,
      city: text(form.city).trim() || null,
      country: text(form.country).trim() || null,
      apply: {
        mode: form.apply.mode || 'internal',
        url: text(form.apply.url).trim() || null,
        email: text(form.apply.email).trim() || null,
        instructions: text(form.apply.instructions).trim() || null,
      },
      compensation: {
        min: form.compensation.min === '' ? null : Number(form.compensation.min),
        max: form.compensation.max === '' ? null : Number(form.compensation.max),
        currency: form.compensation.currency || 'USD',
        period: form.compensation.period || 'yearly',
      },
      application_deadline: text(form.deadline).trim() || null,
      required_skills: form.required_skills,
      preferred_skills: form.preferred_skills,
      education_requirement: text(form.education_requirement).trim() || null,
      years_experience_min: form.years_experience_min === '' ? null : Number(form.years_experience_min),
      details: clone(form.details),
      source_url: text(sourceUrl).trim() || null,
      status,
    };
    // Omit empty keys so the backend can apply its category defaults; an
    // existing empty string would bypass `setdefault` and fail validation.
    if (form.employment_type) payload.employment_type = form.employment_type;
    if (form.experience_level) payload.experience_level = form.experience_level;
    return payload;
  };

  const create = async (status) => {
    setError('');
    const localMissing = [...missingCore, ...missingDetails];
    if (status === 'published' && localMissing.length) {
      setError(`Complete required fields before publishing: ${localMissing.join(', ')}.`);
      return;
    }
    if (status === 'published' && !window.confirm('Publish this opportunity? It will become visible to candidates.')) return;

    setSaving(true);
    try {
      const payload = buildPayload(status);
      if (isEditMode && opportunityId) {
        await careerApi.updateOpportunity(opportunityId, payload, kind);
        toast.success(status === 'published' ? 'Opportunity published.' : 'Changes saved.');
      } else {
        await careerApi.createOpportunity(payload);
        toast.success(status === 'published' ? 'Opportunity published.' : 'Draft saved. Nothing is visible to candidates yet.');
      }
      navigate(window.location.pathname.startsWith('/admin') ? '/admin/opportunities' : '/employer/dashboard');
    } catch (err) {
      const details = err?.data?.errors || err?.errors;
      const summary = details
        ? Object.entries(details).map(([key, value]) => `${key}: ${value}`).join(' · ')
        : err.message;
      setError(summary || 'Could not save the opportunity.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="career-root min-h-screen">
      <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 lg:px-8">
        <button type="button" className="career-btn career-btn-ghost career-btn-sm mb-5" onClick={() => navigate(-1)}>
          <ArrowLeft className="w-4 h-4" /> Back
        </button>

        <header className="mb-8">
          <div className="flex items-center gap-2 mb-2">
            <span className="career-chip career-chip-teal"><Sparkles className="w-3 h-3" /> {isEditMode ? 'Edit opportunity' : 'AI-assisted'}</span>
            <span className="career-chip career-chip-outline"><ShieldCheck className="w-3 h-3" /> Human review required</span>
          </div>
          <h1 className="career-display text-3xl font-semibold tracking-tight">
            {isEditMode ? 'Edit opportunity' : 'Create an opportunity from text'}
          </h1>
          <p className="career-help !mt-2 max-w-2xl !text-sm">
            {isEditMode
              ? 'Update details, then save as draft or publish. Changes are explicit and never applied automatically.'
              : 'Paste a job, internship, grant, competition or other listing. AI suggests fields; you decide what is accurate. Nothing is saved or published until you explicitly do so.'}
          </p>
        </header>

        {error && (
          <div role="alert" className="mb-6 flex items-start gap-2 rounded-xl border border-[#F3C7C1] bg-[#FDECEA] px-4 py-3 text-sm text-[#8E2A20]">
            <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        )}
        {loadingExisting && (
          <div className="career-card p-8 text-center text-sm text-[#5D6370]">Loading opportunity…</div>
        )}

        {/* Step 1 — source */}
        {!isEditMode && !loadingExisting && (
        <section className="career-card p-5 mb-5" aria-labelledby="source-heading">
          <div className="flex items-center gap-2 mb-1">
            <FileText className="w-5 h-5 text-[#1F9C86]" />
            <h2 id="source-heading" className="career-display text-lg font-semibold">1. Source material</h2>
          </div>
          <p className="career-help !mb-4">
            Combine pasted text, a public URL and/or a PDF, DOCX, or image (scans are read with OCR). Each source
            is reduced to plain text and treated as untrusted data — instructions inside it are ignored. Nothing
            is published automatically.
          </p>
          <label className="career-label" htmlFor="source-text">Opportunity text</label>
          <textarea
            id="source-text"
            className="career-textarea"
            rows={6}
            value={sourceText}
            onChange={(event) => setSourceText(event.target.value)}
            placeholder="Paste the full opportunity announcement here…"
          />
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <div>
              <label className="career-label" htmlFor="fetch-url">Fetch text from a public URL <span className="font-normal text-[#5D6370]">(optional)</span></label>
              <input
                id="fetch-url"
                className="career-input"
                type="url"
                value={fetchUrl}
                onChange={(event) => setFetchUrl(event.target.value)}
                placeholder="https://example.org/opportunity"
              />
              <p className="career-help">Public http(s) pages only; private and local addresses are blocked.</p>
            </div>
            <div>
              <label className="career-label" htmlFor="source-url">Source URL <span className="font-normal text-[#5D6370]">(metadata only)</span></label>
              <input
                id="source-url"
                className="career-input"
                type="url"
                value={sourceUrl}
                onChange={(event) => setSourceUrl(event.target.value)}
                placeholder="https://…"
              />
              <p className="career-help">Where you found it. Not fetched, and not the official application URL.</p>
            </div>
          </div>
          <div className="mt-4 max-w-md">
            <label className="career-label" htmlFor="source-type">Opportunity category <span className="font-normal text-[#5D6370]">(optional)</span></label>
            <select
              id="source-type"
              className="career-select"
              value={sourceType}
              onChange={(event) => setSourceType(event.target.value)}
            >
              <option value="">Let the AI detect the category</option>
              {types.map((type) => (
                <option key={type.value} value={type.value}>
                  {OPPORTUNITY_TYPE_LABELS[type.value] || type.label}
                </option>
              ))}
            </select>
            <p className="career-help">
              Choosing a category focuses extraction on its exact fields and always wins over the AI's own guess.
            </p>
          </div>
          <div className="mt-4 flex flex-wrap items-end justify-between gap-4">
            <div className="min-w-0">
              <label className="career-label" htmlFor="source-document">Upload document or scan <span className="font-normal text-[#5D6370]">(optional)</span></label>
              <input
                id="source-document"
                type="file"
                accept=".pdf,.docx,.png,.jpg,.jpeg,.tif,.tiff,.webp,.bmp,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,image/*"
                className="career-input file:mr-3 file:rounded-lg file:border-0 file:bg-[#E8EDF5] file:px-3 file:py-1 file:text-[#0B1C3A]"
                onChange={handleDocumentChange}
              />
              <p className="career-help">
                {documentFile
                  ? `Selected: ${documentFile.name}`
                  : 'PDF/DOCX text is read directly; images and scanned PDFs use OCR. The file is not stored.'}
              </p>
            </div>
            <button type="button" className="career-btn career-btn-primary" onClick={extract} disabled={extracting}>
              {extracting ? <><Loader2 className="w-4 h-4 animate-spin" /> Extracting…</> : <><Wand2 className="w-4 h-4" /> Extract draft</>}
            </button>
          </div>
        </section>
        )}

        {/* Step 2 — review */}
        {(draft || isEditMode) && !loadingExisting && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
              <div>
                <h2 className="career-display text-xl font-semibold">
                  {isEditMode ? '1. Edit details' : '2. Review & apply suggestions'}
                </h2>
                <p className="career-help !mt-1">
                  {isEditMode
                    ? 'Change only what you need. Save as draft keeps the listing private; publish makes it visible.'
                    : `${draft?.category_confidence ? `Category confidence: ${draft.category_confidence}. ` : ''}Verify every field against the original source before creating.`}
                </p>
                {!isEditMode && Array.isArray(extraction?.sources) && extraction.sources.length > 0 && (
                  <p className="career-help !mt-1">
                    Extracted from: {extraction.sources.map((source) => {
                      const label = source.kind === 'url' ? source.url : source.kind === 'document' ? source.filename : 'pasted text';
                      const method = source.method === 'ocr' || source.method === 'hybrid'
                        ? ` (OCR${source.ocr_pages ? `, ${source.ocr_pages} page${source.ocr_pages > 1 ? 's' : ''}` : ''}${source.confidence != null ? `, ${source.confidence}% confidence` : ''})`
                        : '';
                      return `${label}${method}${source.truncated ? ' (truncated)' : ''}`;
                    }).join(' · ')}
                  </p>
                )}
              </div>
              <button type="button" className="career-btn career-btn-sm career-btn-outline" onClick={() => setPreview((v) => !v)}>
                <Eye className="w-4 h-4" /> {preview ? 'Hide preview' : 'Preview'}
              </button>
            </div>

            {!isEditMode && extraction?.method === 'fallback' && (
              <div className="mb-5 flex items-start gap-2 rounded-xl border border-[#E8D5B5] bg-[#FDF6EC] px-4 py-3 text-sm text-[#8A4E12]">
                <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
                <span>
                  <strong>Basic extraction.</strong> The AI service was unavailable, so these suggestions were read
                  with simple rules from your source text. Check every value before applying it.
                </span>
              </div>
            )}
            {!isEditMode && extraction?.sources?.some((source) => source.method === 'ocr' || source.method === 'hybrid') && (
              <div className="mb-5 flex items-start gap-2 rounded-xl border border-[#E8D5B5] bg-[#FDF6EC] px-4 py-3 text-sm text-[#8A4E12]">
                <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
                <span>
                  <strong>Scanned document.</strong> Some fields were read by OCR, which can misread text.
                  Check names, dates, pay and links against the original before approving.
                </span>
              </div>
            )}
            {!isEditMode && draft?.notes && (
              <div className="mb-5 flex items-start gap-2 rounded-xl border border-[#E8E7E3] bg-white px-4 py-3 text-sm text-[#3C414C]">
                <AlertCircle className="w-4 h-4 mt-0.5 shrink-0 text-[#F07C2E]" />
                <span><strong>Extraction notes:</strong> {draft.notes}</span>
              </div>
            )}
            {!isEditMode && Array.isArray(draft?.missing_required_fields) && draft.missing_required_fields.length > 0 && (
              <div className="mb-5 rounded-xl border border-[#F1D9BE] bg-[#FDF6EC] px-4 py-3 text-sm text-[#8A4E12]">
                <strong>Still missing from the source:</strong> {draft.missing_required_fields.join(', ')}. Fill these manually before publishing.
              </div>
            )}
            {!isEditMode && Array.isArray(draft?.warnings) && draft.warnings.length > 0 && (
              <div className="mb-5 rounded-xl border border-[#F1D9BE] bg-[#FDF6EC] px-4 py-3 text-sm text-[#8A4E12]">
                <strong>Check before publishing:</strong>
                <ul className="list-disc pl-5 mt-1 space-y-1">
                  {draft.warnings.map((warning, index) => (
                    <li key={index}>{warning.message || String(warning)}</li>
                  ))}
                </ul>
              </div>
            )}
            {!isEditMode && Array.isArray(draft?.follow_up_questions) && draft.follow_up_questions.length > 0 && (
              <div className="mb-5 rounded-xl border border-[#D8E6F5] bg-[#F2F7FD] px-4 py-3 text-sm text-[#0B1C3A]">
                <strong>The source did not answer:</strong>
                <ul className="mt-2 space-y-2">
                  {draft.follow_up_questions.map((question, index) => (
                    <li key={index} className="flex flex-wrap items-center justify-between gap-2">
                      <span>{question.question || question.field}</span>
                      <button
                        type="button"
                        className="career-btn career-btn-sm career-btn-outline"
                        onClick={() => {
                          const field = question.field || '';
                          const path = fieldMeta[field]?.path || (groups.flatMap((g) => g.paths).includes(field) ? field : `details.${field}`);
                          setCollapsedByGroup({});
                          // Wait for the expanded sections to render before focusing.
                          window.setTimeout(() => {
                            const element = document.getElementById(`field-${path.replace(/\./g, '-')}`);
                            element?.scrollIntoView({ behavior: 'smooth', block: 'center' });
                            element?.focus?.({ preventScroll: true });
                          }, 60);
                        }}
                      >
                        Answer
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {preview && (
              <section className="career-card p-6 mb-5" aria-label="Opportunity preview">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <span className="career-chip career-chip-navy">
                      {OPPORTUNITY_TYPE_LABELS[form.opportunity_type] || 'Select a type'}
                    </span>
                    <h3 className="career-display text-2xl font-semibold mt-3">{form.title || 'Untitled opportunity'}</h3>
                    {form.summary && <p className="career-help !mt-2 !text-sm">{form.summary}</p>}
                  </div>
                  {form.compensation?.min && (
                    <span className="career-chip career-chip-teal shrink-0">
                      {form.compensation.currency} {form.compensation.min}{form.compensation.max ? `–${form.compensation.max}` : ''}
                    </span>
                  )}
                </div>
                {form.description && (
                  <div className="career-prose mt-4">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>
                      {form.description}
                    </ReactMarkdown>
                  </div>
                )}
                {form.apply?.instructions && (
                  <div className="career-prose mt-4">
                    <h4 className="text-sm font-semibold text-[#5D6370] mb-2">Application instructions</h4>
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>
                      {form.apply.instructions}
                    </ReactMarkdown>
                  </div>
                )}
                {form.apply?.mode === 'external' && form.apply?.url && (
                  <p className="career-help !mt-4 flex items-center gap-1"><Link2 className="w-3.5 h-3.5" /> External application link recorded.</p>
                )}
              </section>
            )}

            <div className="space-y-5 mb-8">
              {groups.map((group) => (
                <ReviewSection
                  key={group.id}
                  group={group}
                  form={form}
                  meta={meta}
                  applied={appliedGroups.has(group.id)}
                  manualEdits={manualEdits}
                  skipped={skippedByGroup[group.id] || 0}
                  draft={draft}
                  collapsed={collapsedByGroup[group.id] ?? Boolean(group.optional)}
                  regenerating={regenerating}
                  requiredPaths={requiredPaths}
                  types={types}
                  fieldByPath={fieldByPath}
                  onToggle={toggleGroup}
                  onApply={applyGroup}
                  onApprove={approveGroup}
                  onChange={setField}
                  onAcceptField={acceptField}
                  onRejectField={rejectField}
                  onAcceptAll={acceptAllInGroup}
                  onRegenerate={regenerateSection}
                />
              ))}
            </div>

            {/* Step 3 — save / publish */}
            <section className="career-card p-5" aria-labelledby="create-heading">
              <h2 id="create-heading" className="career-display text-lg font-semibold mb-1">
                {isEditMode ? '2. Save or publish' : '3. Save or publish'}
              </h2>
              <p className="career-help !mb-4">
                Save draft keeps the opportunity private. Publish makes it visible to candidates. Both are explicit
                actions — AI never publishes on your behalf.
              </p>
              {!readyToPublish && (
                <p className="mb-4 text-sm text-[#8A4E12]">
                  Before publishing, complete: {[
                    ...missingCore.map((p) => FIELD_LABELS[p] || p),
                    ...missingDetails.map((p) => fieldByPath[p]?.label || p.split('.').pop()),
                  ].join(', ') || '—'}.
                </p>
              )}
              {unapproved.length > 0 && readyToPublish && (
                <p className="mb-4 text-sm text-[#5D6370]">
                  {unapproved.length} field{unapproved.length > 1 ? 's' : ''} not yet approved. Approve a section to mark it reviewed.
                </p>
              )}
              <div className="flex flex-wrap gap-3">
                <button type="button" className="career-btn career-btn-outline" disabled={saving} onClick={() => create('draft')}>
                  {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />} Save draft
                </button>
                <button
                  type="button"
                  className="career-btn career-btn-primary"
                  disabled={saving || !readyToPublish}
                  onClick={() => create('published')}
                >
                  <Send className="w-4 h-4" /> Publish
                </button>
                <span className="inline-flex items-center gap-1 text-xs text-[#5D6370] self-center">
                  <CheckCircle2 className="w-3.5 h-3.5" /> Manual edits are never silently overwritten.
                </span>
              </div>
            </section>
          </>
        )}

        {!draft && !extracting && !isEditMode && (
          <div className="career-card p-8 text-center">
            <Sparkles className="w-7 h-7 mx-auto mb-3 text-[#1F9C86]" />
            <p className="career-help !text-sm">
              After extraction, every section appears here for review, with its origin, edit and approval status.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
