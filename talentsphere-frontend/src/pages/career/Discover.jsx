import { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  ChevronLeft, ChevronRight, Filter, RotateCcw, Search, SlidersHorizontal, X,
} from 'lucide-react';
import { toast } from 'sonner';
import { careerApi, OPPORTUNITY_TYPE_GROUPS, OPPORTUNITY_TYPE_LABELS } from '../../services/career';
import { EmptyState, ErrorState, OpportunityCard, Spinner } from '../../components/career/ui';

const DEFAULT_FILTERS = {
  q: '',
  types: '',
  country: '',
  remote: '',
  deadline_days: '',
  employment_type: '',
  experience_level: '',
  study_level: '',
  funding_type: '',
  work_mode: '',
  delivery_format: '',
  event_category: '',
  event_format: '',
  procurement_category: '',
  partnership_type: '',
  award_category: '',
  target_stage: '',
  individual_or_team: '',
  sort: 'newest',
  page: 1,
  per_page: 12,
};

const DEADLINE_OPTIONS = [
  ['', 'Any deadline'],
  ['7', 'Next 7 days'],
  ['14', 'Next 14 days'],
  ['30', 'Next 30 days'],
  ['90', 'Next 90 days'],
];

const SORT_OPTIONS = [
  ['newest', 'Newest first'],
  ['relevance', 'My match score'],
  ['deadline', 'Deadline soonest'],
  ['compensation', 'Compensation'],
];

const EMPLOYMENT_TYPE_OPTIONS = [
  ['full-time', 'Full-time'], ['part-time', 'Part-time'], ['contract', 'Contract'],
  ['internship', 'Internship'], ['freelance', 'Freelance'], ['temporary', 'Temporary'],
];

const EXPERIENCE_LEVEL_OPTIONS = [
  ['entry', 'Entry level'], ['mid', 'Mid level'], ['senior', 'Senior'],
  ['lead', 'Lead'], ['executive', 'Executive'],
];

const STUDY_LEVEL_OPTIONS = [
  ['undergraduate', 'Undergraduate'], ['graduate', 'Graduate'], ['postgraduate', 'Postgraduate'],
  ['phd', 'PhD'], ['vocational', 'Vocational'],
];

const FUNDING_TYPE_OPTIONS = [
  ['full', 'Fully funded'], ['partial', 'Partially funded'], ['tuition-only', 'Tuition only'],
  ['living-expenses', 'Living expenses'], ['other', 'Other'],
];

const WORK_MODE_OPTIONS = [['on-site', 'On-site'], ['hybrid', 'Hybrid'], ['remote', 'Remote']];
const DELIVERY_FORMAT_OPTIONS = [['in_person', 'In person'], ['online', 'Online'], ['hybrid', 'Hybrid']];
const EVENT_FORMAT_OPTIONS = [['in_person', 'In person'], ['online', 'Online'], ['hybrid', 'Hybrid']];

const EVENT_CATEGORY_OPTIONS = [
  ['conference', 'Conference'], ['professional_event', 'Professional event'], ['seminar', 'Seminar'],
  ['workshop', 'Workshop'], ['meetup', 'Meetup'], ['community_event', 'Community event'], ['other', 'Other'],
];

const PROCUREMENT_CATEGORY_OPTIONS = [
  ['goods', 'Goods'], ['works', 'Works'], ['services', 'Services'],
  ['consultancy', 'Consultancy'], ['other', 'Other'],
];

const PARTNERSHIP_TYPE_OPTIONS = [
  ['strategic', 'Strategic'], ['technology', 'Technology'], ['research', 'Research'],
  ['distribution', 'Distribution'], ['sponsorship', 'Sponsorship'], ['other', 'Other'],
];

const AWARD_CATEGORY_OPTIONS = [
  ['academic', 'Academic'], ['innovation', 'Innovation'], ['community', 'Community'],
  ['leadership', 'Leadership'], ['research', 'Research'], ['other', 'Other'],
];

const TARGET_STAGE_OPTIONS = [['idea', 'Idea'], ['seed', 'Seed'], ['early', 'Early'], ['growth', 'Growth']];
const INDIVIDUAL_OR_TEAM_OPTIONS = [['individual', 'Individual'], ['team', 'Team'], ['both', 'Individual or team']];

/* Structured filters accepted by GET /api/opportunities. The first four are
   always shown; the rest are contextual and only appear for relevant types. */
const STRUCTURED_FILTERS = [
  { key: 'employment_type', label: 'Employment', any: 'Any employment type', options: EMPLOYMENT_TYPE_OPTIONS },
  { key: 'experience_level', label: 'Experience', any: 'Any experience level', options: EXPERIENCE_LEVEL_OPTIONS },
  { key: 'study_level', label: 'Study level', any: 'Any study level', options: STUDY_LEVEL_OPTIONS },
  { key: 'funding_type', label: 'Funding', any: 'Any funding coverage', options: FUNDING_TYPE_OPTIONS },
  { key: 'work_mode', label: 'Work mode', any: 'Any work mode', options: WORK_MODE_OPTIONS },
  { key: 'delivery_format', label: 'Delivery', any: 'Any delivery format', options: DELIVERY_FORMAT_OPTIONS },
  { key: 'event_format', label: 'Event format', any: 'Any event format', options: EVENT_FORMAT_OPTIONS },
  { key: 'event_category', label: 'Event type', any: 'Any event type', options: EVENT_CATEGORY_OPTIONS },
  { key: 'procurement_category', label: 'Procurement', any: 'Any procurement category', options: PROCUREMENT_CATEGORY_OPTIONS },
  { key: 'partnership_type', label: 'Partnership', any: 'Any partnership type', options: PARTNERSHIP_TYPE_OPTIONS },
  { key: 'award_category', label: 'Award', any: 'Any award category', options: AWARD_CATEGORY_OPTIONS },
  { key: 'target_stage', label: 'Stage', any: 'Any stage', options: TARGET_STAGE_OPTIONS },
  { key: 'individual_or_team', label: 'Entry', any: 'Any entry type', options: INDIVIDUAL_OR_TEAM_OPTIONS },
];

const STRUCTURED_FILTER_BY_KEY = Object.fromEntries(STRUCTURED_FILTERS.map((filter) => [filter.key, filter]));
const ALWAYS_VISIBLE_FILTERS = ['employment_type', 'experience_level', 'study_level', 'funding_type'];
const JOB_TYPE_VALUES = [
  'full_time_job', 'part_time_job', 'remote_job', 'contract_job', 'temporary_job',
  'internship', 'apprenticeship', 'graduate_program', 'freelance',
];

const CONTEXTUAL_FILTERS = [
  { key: 'event_category', when: ['event'] },
  { key: 'procurement_category', when: ['tender'] },
  { key: 'partnership_type', when: ['partnership'] },
  { key: 'award_category', when: ['award'] },
  { key: 'target_stage', when: ['entrepreneurship'] },
  { key: 'delivery_format', when: ['training'] },
  { key: 'event_format', when: ['hackathon', 'event'] },
  { key: 'individual_or_team', when: ['competition', 'hackathon'] },
  { key: 'work_mode', when: JOB_TYPE_VALUES },
];

function FilterSelect({ id, filter, value, onChange }) {
  return (
    <div>
      <label className="career-label" htmlFor={id}>{filter.label}</label>
      <select id={id} className="career-select" value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">{filter.any}</option>
        {filter.options.map(([optionValue, optionLabel]) => (
          <option key={optionValue} value={optionValue}>{optionLabel}</option>
        ))}
      </select>
    </div>
  );
}

function initialFilters(searchParams) {
  const page = Number(searchParams.get('page'));
  return {
    ...DEFAULT_FILTERS,
    ...Object.fromEntries(searchParams.entries()),
    page: Number.isFinite(page) && page > 0 ? page : 1,
  };
}

export default function Discover() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initial = useMemo(() => initialFilters(searchParams), []); // eslint-disable-line react-hooks/exhaustive-deps
  const [filters, setFilters] = useState(initial);
  const [searchInput, setSearchInput] = useState(initial.q);
  const [types, setTypes] = useState([]);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [showFilters, setShowFilters] = useState(false);

  useEffect(() => {
    careerApi.getTypes().then((result) => setTypes(result.types || [])).catch(() => {});
  }, []);

  const load = useCallback(async (current) => {
    setLoading(true);
    setError(null);
    try {
      const result = await careerApi.discover(current);
      setData(result);
      const params = new URLSearchParams();
      Object.entries(current).forEach(([key, value]) => {
        if (value && !(key === 'page' && value === 1) && !(key === 'sort' && value === 'newest')) params.set(key, value);
      });
      setSearchParams(params, { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [setSearchParams]);

  useEffect(() => { load(initial); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const update = (patch) => {
    const next = { ...filters, ...patch, page: patch.page || 1 };
    setFilters(next);
    load(next);
  };

  const reset = () => {
    setSearchInput('');
    setFilters(DEFAULT_FILTERS);
    load(DEFAULT_FILTERS);
  };

  const submitSearch = (event) => {
    event.preventDefault();
    update({ q: searchInput.trim() });
  };

  const toggleType = (value) => {
    const selected = filters.types ? filters.types.split(',') : [];
    const next = selected.includes(value) ? selected.filter((item) => item !== value) : [...selected, value];
    update({ types: next.join(',') });
  };

  const selectedTypes = filters.types ? filters.types.split(',') : [];

  const typeGroups = useMemo(() => {
    const byValue = new Map(types.map((type) => [type.value, type]));
    const groupedValues = new Set(OPPORTUNITY_TYPE_GROUPS.flatMap((group) => group.values));
    const groups = OPPORTUNITY_TYPE_GROUPS
      .map((group) => ({
        label: group.label,
        types: group.values.map((value) => byValue.get(value)).filter(Boolean),
      }))
      .filter((group) => group.types.length > 0);
    const rest = types.filter((type) => !groupedValues.has(type.value));
    if (rest.length > 0) groups.push({ label: 'Other', types: rest });
    return groups;
  }, [types]);

  const isTypeSelected = (value) => selectedTypes.includes(value);
  const visibleContextualFilters = CONTEXTUAL_FILTERS.filter((filter) => filter.when.some(isTypeSelected));
  const structuredChips = STRUCTURED_FILTERS
    .filter((filter) => filters[filter.key])
    .map((filter) => {
      const option = filter.options.find(([value]) => value === filters[filter.key]);
      return {
        key: filter.key,
        label: `${filter.label}: ${option ? option[1] : String(filters[filter.key]).replace(/_/g, ' ')}`,
      };
    });

  const activeChips = [
    ...(filters.q ? [{ key: 'q', label: `“${filters.q}”` }] : []),
    ...selectedTypes.map((value) => ({
      key: 'types',
      label: OPPORTUNITY_TYPE_LABELS[value] || value.replace(/_/g, ' '),
      value,
    })),
    ...structuredChips,
    ...(filters.country ? [{ key: 'country', label: `Country: ${filters.country}` }] : []),
    ...(filters.remote === 'true' ? [{ key: 'remote', label: 'Remote only' }] : []),
    ...(filters.deadline_days ? [{
      key: 'deadline_days',
      label: DEADLINE_OPTIONS.find(([value]) => value === filters.deadline_days)?.[1],
    }] : []),
  ];
  const hasFilters = activeChips.length > 0;
  const total = data?.pagination?.total ?? 0;

  const removeChip = (chip) => {
    if (chip.key === 'types') {
      update({ types: selectedTypes.filter((value) => value !== chip.value).join(',') });
      return;
    }
    if (chip.key === 'q') setSearchInput('');
    update({ [chip.key]: '' });
  };

  const filterPanel = (
    <div className="career-card p-5 lg:sticky lg:top-24 lg:max-h-[calc(100vh-120px)] lg:overflow-y-auto">
      <div className="mb-5 flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-[15px] font-semibold text-[#0B1C3A]">
          <SlidersHorizontal size={16} />Refine
        </h2>
        {hasFilters && (
          <button type="button" className="text-xs font-semibold text-[#146B5C] hover:underline" onClick={reset}>Clear all</button>
        )}
      </div>

      <fieldset>
        <legend className="career-section-title mb-3">Opportunity type</legend>
        <div className="space-y-4">
          {typeGroups.map((group) => (
            <div key={group.label}>
              <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-[#8A919C]">{group.label}</p>
              <div className="space-y-1.5">
                {group.types.map((type) => (
                  <label key={type.value} className="flex cursor-pointer items-center gap-2.5 text-sm text-[#33404F]">
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-[#0B1C3A]"
                      checked={selectedTypes.includes(type.value)}
                      onChange={() => toggleType(type.value)}
                    />
                    <span>{type.label}</span>
                    {data?.facets?.[type.value] ? (
                      <span className="ml-auto text-xs tabular-nums text-[#8A919C]">{data.facets[type.value]}</span>
                    ) : null}
                  </label>
                ))}
              </div>
            </div>
          ))}
        </div>
      </fieldset>

      <fieldset className="mt-6 border-t border-[#E3E1DC] pt-5">
        <legend className="career-section-title mb-3">Refine further</legend>
        <div className="space-y-4">
          {ALWAYS_VISIBLE_FILTERS.map((key) => (
            <FilterSelect
              key={key}
              id={`filter-${key}`}
              filter={STRUCTURED_FILTER_BY_KEY[key]}
              value={filters[key]}
              onChange={(value) => update({ [key]: value })}
            />
          ))}
          {visibleContextualFilters.map((filter) => (
            <FilterSelect
              key={filter.key}
              id={`filter-${filter.key}`}
              filter={STRUCTURED_FILTER_BY_KEY[filter.key]}
              value={filters[filter.key]}
              onChange={(value) => update({ [filter.key]: value })}
            />
          ))}
        </div>
      </fieldset>

      <div className="mt-6 space-y-5 border-t border-[#E3E1DC] pt-5">
        <div>
          <label className="career-label" htmlFor="country">Country or city</label>
          <input
            id="country"
            className="career-input"
            placeholder="Rwanda"
            value={filters.country}
            onChange={(event) => setFilters((current) => ({ ...current, country: event.target.value }))}
            onBlur={(event) => update({ country: event.target.value.trim() })}
          />
        </div>
        <div>
          <label className="career-label" htmlFor="deadline">Deadline</label>
          <select id="deadline" className="career-select" value={filters.deadline_days} onChange={(event) => update({ deadline_days: event.target.value })}>
            {DEADLINE_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>
        <label className="flex cursor-pointer items-center gap-2.5 text-sm text-[#33404F]">
          <input
            type="checkbox"
            className="h-4 w-4 accent-[#0B1C3A]"
            checked={filters.remote === 'true'}
            onChange={(event) => update({ remote: event.target.checked ? 'true' : '' })}
          />
          Remote opportunities only
        </label>
      </div>
      <button type="button" className="career-btn career-btn-primary mt-6 w-full lg:hidden" onClick={() => setShowFilters(false)}>
        Show {total} {total === 1 ? 'opportunity' : 'opportunities'}
      </button>
    </div>
  );

  return (
    <div className="mx-auto max-w-[1200px] px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
      <header className="mb-7">
        <p className="career-section-title mb-2">Discover</p>
        <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A] md:text-[42px]">
          Find the opportunity worth your time.
        </h1>
        <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-[#5D6B7E]">
          Every open job, scholarship, fellowship, grant and programme in one directory.
          A score shows relevance only — eligibility is checked separately.
        </p>
      </header>

      <form onSubmit={submitSearch} className="career-card mb-4 flex flex-col gap-3 p-3 sm:flex-row" role="search">
        <div className="relative flex-1">
          <Search size={18} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#5D6B7E]" aria-hidden="true" />
          <input
            className="career-input !border-0 !pl-11 !shadow-none focus:!ring-0"
            placeholder="Role, skill, organisation or keyword"
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            aria-label="Search opportunities"
          />
          {searchInput && (
            <button type="button" className="absolute right-3 top-1/2 -translate-y-1/2 rounded-full p-1 text-[#8A919C] hover:bg-[#F1EFEB] hover:text-[#0B1C3A]" aria-label="Clear search" onClick={() => { setSearchInput(''); update({ q: '' }); }}>
              <X size={15} />
            </button>
          )}
        </div>
        <div className="flex gap-2">
          <button type="button" className="career-btn career-btn-outline lg:hidden" onClick={() => setShowFilters(true)} aria-expanded={showFilters}>
            <Filter size={16} />Filters{selectedTypes.length ? ` (${selectedTypes.length})` : ''}
          </button>
          <button type="submit" className="career-btn career-btn-primary">Search</button>
        </div>
      </form>

      <div className="mb-5 -mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:px-0" aria-label="Opportunity type shortcuts">
        <button
          type="button"
          className={`career-chip shrink-0 !px-4 !py-2 ${selectedTypes.length === 0 ? 'career-chip-navy' : 'career-chip-outline'}`}
          aria-pressed={selectedTypes.length === 0}
          onClick={() => update({ types: '' })}
        >
          All types
        </button>
        {types.map((type) => (
          <button
            key={type.value}
            type="button"
            className={`career-chip shrink-0 !px-4 !py-2 ${selectedTypes.includes(type.value) ? 'career-chip-navy' : 'career-chip-outline'}`}
            aria-pressed={selectedTypes.includes(type.value)}
            onClick={() => toggleType(type.value)}
          >
            {type.label}
            {data?.facets?.[type.value] ? <span className="ml-1.5 tabular-nums opacity-70">{data.facets[type.value]}</span> : null}
          </button>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-[250px_1fr]">
        <aside className={`${showFilters ? 'fixed inset-x-0 bottom-0 top-16 z-50 overflow-y-auto rounded-t-2xl bg-[#F7F5F2] p-4 shadow-2xl' : 'hidden'} lg:block lg:static lg:z-auto lg:overflow-visible lg:bg-transparent lg:p-0 lg:shadow-none`}>
          {filterPanel}
        </aside>
        {showFilters && (
          <button type="button" className="fixed inset-0 z-40 bg-[#0B1C3A]/40 lg:hidden" aria-label="Close filters" onClick={() => setShowFilters(false)} />
        )}

        <section aria-live="polite">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-[#5D6B7E]">
              <strong className="text-[#0B1C3A] tabular-nums">{total}</strong> open {total === 1 ? 'opportunity' : 'opportunities'}
              {loading && data ? <span className="ml-2 text-xs">· updating…</span> : null}
            </p>
            <div className="flex items-center gap-2">
              <label className="sr-only" htmlFor="sort">Sort by</label>
              <select
                id="sort"
                className="career-select !w-auto !py-2 text-[13px]"
                value={filters.sort}
                onChange={(event) => update({ sort: event.target.value })}
              >
                {SORT_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
          </div>

          {filters.sort === 'relevance' && (
            <p className="mb-4 rounded-lg bg-[#E3F7F1] px-3 py-2 text-xs leading-relaxed text-[#146B5C]">
              Sorted by the last evaluated match for your profile. Re-evaluate from your career home to refresh scores.
            </p>
          )}

          {hasFilters && (
            <div className="mb-4 flex flex-wrap items-center gap-2">
              {activeChips.map((chip) => (
                <button
                  key={`${chip.key}-${chip.value || chip.label}`}
                  type="button"
                  className="career-chip career-chip-navy !py-1.5"
                  onClick={() => removeChip(chip)}
                  aria-label={`Remove filter ${chip.label}`}
                >
                  {chip.label}<X size={12} className="ml-1" />
                </button>
              ))}
              <button type="button" className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#5D6B7E] hover:text-[#0B1C3A]" onClick={reset}>
                <RotateCcw size={13} />Reset
              </button>
            </div>
          )}

          {loading && !data && <div className="flex justify-center py-20"><Spinner label="Searching open opportunities…" /></div>}
          {error && <ErrorState error={error} onRetry={() => load(filters)} />}
          {!loading && !error && data?.items?.length === 0 && (
            <EmptyState
              title="No open opportunities match those filters"
              description="Try removing a filter, searching a broader role, or checking another opportunity type. Closed listings are never shown as open."
              action={<button type="button" className="career-btn career-btn-primary" onClick={reset}>Reset filters</button>}
              icon={Search}
            />
          )}
          {data?.items?.length > 0 && (
            <div className={`grid gap-4 transition-opacity md:grid-cols-2 ${loading ? 'opacity-60' : ''}`}>
              {data.items.map((item) => (
                <OpportunityCard key={item.id} item={item} onSaveChange={(saved, err) => {
                  if (err) toast.error(err.message);
                  else toast.success(saved ? 'Saved to your shortlist.' : 'Removed from saved.');
                }} />
              ))}
            </div>
          )}
          {data?.pagination?.pages > 1 && (
            <nav className="mt-8 flex items-center justify-center gap-3" aria-label="Results pages">
              <button type="button" className="career-btn career-btn-outline career-btn-sm" disabled={data.pagination.page <= 1} onClick={() => update({ page: data.pagination.page - 1 })}>
                <ChevronLeft size={16} />Previous
              </button>
              <span className="text-sm tabular-nums text-[#5D6B7E]">Page {data.pagination.page} of {data.pagination.pages}</span>
              <button type="button" className="career-btn career-btn-outline career-btn-sm" disabled={data.pagination.page >= data.pagination.pages} onClick={() => update({ page: data.pagination.page + 1 })}>
                Next<ChevronRight size={16} />
              </button>
            </nav>
          )}
        </section>
      </div>
    </div>
  );
}
