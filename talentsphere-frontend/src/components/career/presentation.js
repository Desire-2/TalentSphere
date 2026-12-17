/* Shared presentation rules for unified opportunity cards and detail pages.
   Kept out of ui.jsx so component hot-reload stays reliable. */

/* Only http(s) links are rendered as actions. A listing may contain arbitrary
   text from an external source; the browser must never treat it as a scheme. */
export function safeExternalUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}

export function applyModeLabel(item) {
  const mode = item?.apply?.mode;
  if (mode === 'external' && safeExternalUrl(item.apply.url)) return 'Apply on official website';
  if (mode === 'external' && item.apply.email) return 'Apply by email';
  if (mode === 'external') return 'Follow provider instructions';
  return 'Apply on AfriTech Bridge';
}

/* Preferred fact order per opportunity type. Cards show the first few; the
   detail page renders every key, then any remaining keys in listing order —
   nothing is ever dropped. */
const CATEGORY_FACT_KEYS = {
  full_time_job: ['employment_type', 'experience_level'],
  part_time_job: ['hours_per_week', 'employment_type'],
  remote_job: ['work_mode', 'timezone'],
  contract_job: ['employment_type', 'duration_months', 'rate_min', 'rate_max'],
  temporary_job: ['employment_type', 'duration_months', 'start_date'],
  internship: ['duration_months', 'stipend', 'study_level'],
  apprenticeship: ['duration_months', 'trade', 'qualification_awarded'],
  graduate_program: ['programme_length_months', 'start_date', 'tracks'],
  freelance: ['rate_min', 'rate_max', 'engagement_type'],
  fellowship: ['duration_months', 'stipend', 'focus_area'],
  grant: ['funding_amount', 'project_duration_months'],
  training: ['provider', 'duration', 'certification'],
  research: ['research_area', 'funding_amount', 'duration_months'],
  mentorship: ['duration_months', 'focus_area', 'meeting_frequency'],
  exchange_program: ['destination', 'duration_months', 'study_level'],
  entrepreneurship: ['programme_type', 'funding_available', 'duration'],
  competition: ['prize', 'team_size'],
  hackathon: ['event_dates', 'team_size', 'prize'],
  award: ['award_category', 'prize', 'eligibility_criteria'],
  event: ['event_category', 'event_format', 'event_dates'],
  volunteering: ['commitment_hours', 'duration', 'cause_area'],
  tender: ['procurement_category', 'estimated_value', 'contract_duration'],
  partnership: ['partnership_type', 'focus_area', 'duration'],
  scholarship: ['study_level', 'field_of_study', 'funding_amount'],
  other: ['duration', 'provider', 'focus_area'],
};

const FACT_LABELS = {
  employment_type: 'Employment', experience_level: 'Level', hours_per_week: 'Hours',
  work_mode: 'Work mode', timezone: 'Timezone', duration_months: 'Duration',
  stipend: 'Stipend', study_level: 'Study level', programme_length_months: 'Length',
  start_date: 'Starts', tracks: 'Tracks', focus_area: 'Focus', funding_amount: 'Funding',
  project_duration_months: 'Project length', prize: 'Prize', team_size: 'Team size',
  event_dates: 'Event dates', commitment_hours: 'Commitment', duration: 'Duration',
  cause_area: 'Cause', trade: 'Trade', qualification_awarded: 'Qualification',
  rate_min: 'From', rate_max: 'To', engagement_type: 'Engagement', provider: 'Provider',
  cost: 'Cost', certification: 'Certification', programme_type: 'Programme',
  funding_available: 'Funding available', research_area: 'Research area',
  field_of_study: 'Field', destination: 'Destination',
  meeting_frequency: 'Meeting frequency', eligibility_criteria: 'Eligibility',
  contract_duration: 'Contract length', funding_type: 'Funding coverage',
  delivery_format: 'Delivery format', event_category: 'Event category',
  event_format: 'Event format', procurement_category: 'Procurement category',
  partnership_type: 'Partnership type', award_category: 'Award category',
  target_stage: 'Stage', individual_or_team: 'Entry',
};

function factValue(key, value, details = {}) {
  if (Array.isArray(value)) return value.join(', ');
  if (['duration_months', 'programme_length_months', 'project_duration_months'].includes(key)) {
    return `${value} ${Number(value) === 1 ? 'month' : 'months'}`;
  }
  if (key === 'team_size') return `${value} ${Number(value) === 1 ? 'person' : 'people'}`;
  if (['stipend', 'funding_amount', 'cost', 'rate_min', 'funding_available'].includes(key)) {
    const currency = value?.funding_currency || value?.currency || value?.rate_currency
      || details.funding_currency || details.stipend_currency || details.rate_currency;
    const numeric = typeof value === 'object' ? value.amount : value;
    const amount = Number(numeric);
    if (Number.isFinite(amount)) {
      try {
        return new Intl.NumberFormat(undefined, {
          style: currency ? 'currency' : 'decimal',
          currency: currency || undefined,
          maximumFractionDigits: 0,
        }).format(amount);
      } catch {
        return String(numeric);
      }
    }
  }
  return String(value);
}

export function opportunityFacts(item, limit = 3) {
  const details = item?.details || {};
  const keys = CATEGORY_FACT_KEYS[item?.opportunity_type] || ['duration', 'provider', 'focus_area'];
  const facts = keys
    .map((key) => {
      const value = details[key];
      if (value === undefined || value === null || value === '' || (Array.isArray(value) && !value.length)) return null;
      return { label: FACT_LABELS[key] || key.replace(/_/g, ' '), value: factValue(key, value, details) };
    })
    .filter(Boolean);
  const experience = item?.requirements?.years_experience_min;
  if (facts.length < limit && experience) facts.push({ label: 'Experience', value: `${experience}+ years` });
  return facts.slice(0, limit);
}

/* ---- Structured fact rows for the opportunity detail page ---- */

const DETAIL_MONEY_KEYS = new Set([
  'funding_amount', 'estimated_value', 'registration_fee', 'cost',
  'prize', 'stipend', 'rate_min', 'rate_max',
]);

function humaniseKey(key) {
  return key.replace(/_/g, ' ');
}

function hasDetailValue(value) {
  if (value === undefined || value === null || value === '') return false;
  if (Array.isArray(value) && value.length === 0) return false;
  return true;
}

/* "2026-03-01" or a full ISO timestamp → "1 Mar 2026". Anything else is null. */
function readableDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}/.test(value)) return null;
  const date = new Date(value.length === 10 ? `${value}T00:00:00` : value);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

function groupedNumber(value) {
  try {
    return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(value);
  } catch {
    return String(value);
  }
}

function numericValue(key, value) {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  const isNumericString = typeof value === 'string' && /^-?\d+(\.\d+)?$/.test(value.trim());
  if (isNumericString && DETAIL_MONEY_KEYS.has(key)) return Number(value.trim());
  return null;
}

/* booleans → Yes/No, arrays → " · " joined, dates → readable, money and
   numbers → grouped thousands, everything else → String(value). */
function formatDetailValue(key, value, currency) {
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) {
    return value
      .map((entry) => formatDetailValue(key, entry, currency))
      .filter((entry) => entry !== '')
      .join(' · ');
  }
  if (value && typeof value === 'object') {
    if (value.amount !== undefined) return formatDetailValue(key, value.amount, value.currency || currency);
    return String(value);
  }
  const numeric = numericValue(key, value);
  if (numeric !== null) {
    const formatted = groupedNumber(numeric);
    return currency ? `${formatted} ${currency}` : formatted;
  }
  if (typeof value === 'string') {
    const date = readableDate(value);
    if (date) return date;
  }
  return String(value);
}

/* "<base>_currency" / "rate_currency" keys are folded into the amount they
   belong to (e.g. funding_amount + funding_currency → "50,000 USD") instead of
   being rendered as their own row. Unmatched currency keys still render. */
function splitCurrencyKeys(details) {
  const currencyByAmount = {};
  const folded = new Set();
  Object.keys(details).forEach((key) => {
    if (!key.endsWith('_currency')) return;
    const currency = details[key];
    if (typeof currency !== 'string' || !currency) return;
    const base = key.slice(0, -'_currency'.length);
    const targets = [`${base}_amount`, base, ...(base === 'rate' ? ['rate_min', 'rate_max'] : [])];
    targets.forEach((target) => {
      if (target === key || !hasDetailValue(details[target]) || typeof details[target] === 'object') return;
      currencyByAmount[target] = currency;
      folded.add(key);
    });
  });
  return { currencyByAmount, folded };
}

function detailLabel(key, fieldMetadata, usedLabels) {
  const label = fieldMetadata?.[key]?.label || FACT_LABELS[key] || humaniseKey(key);
  if (!usedLabels.has(label)) return label;
  return humaniseKey(key); // keys are unique, so this stays unique too
}

/* Every detail entry as a labelled fact row: preferred keys for the category
   first, then any remaining keys. Labels come from field_metadata when the
   page has it, otherwise from the curated map, otherwise humanised. */
export function opportunityDetailFacts(item, fieldMetadata = {}) {
  const details = item?.details || {};
  const preferred = CATEGORY_FACT_KEYS[item?.opportunity_type] || [];
  const preferredSet = new Set(preferred);
  const orderedKeys = [
    ...preferred.filter((key) => hasDetailValue(details[key])),
    ...Object.keys(details).filter((key) => !preferredSet.has(key) && hasDetailValue(details[key])),
  ];
  const { currencyByAmount, folded } = splitCurrencyKeys(details);
  const usedLabels = new Set();
  return orderedKeys
    .filter((key) => !folded.has(key))
    .map((key) => {
      const label = detailLabel(key, fieldMetadata, usedLabels);
      usedLabels.add(label);
      return { key, label, value: formatDetailValue(key, details[key], currencyByAmount[key]) };
    })
    .filter((fact) => fact.value !== '');
}
