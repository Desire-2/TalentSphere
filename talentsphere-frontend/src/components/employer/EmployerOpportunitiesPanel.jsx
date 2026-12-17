import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowUpRight, CalendarClock, Clock3, Loader2, PauseCircle, Pencil, PlayCircle,
  RefreshCw, Sparkles, XCircle,
} from 'lucide-react';
import { toast } from 'sonner';
import { careerApi, OPPORTUNITY_TYPE_LABELS } from '../../services/career';
import {
  missingRequiredFields, opportunityEditUrl, statusActionPlan, statusLabel, statusMeta,
} from '../career/opportunityStatus';

/* One icon per status change; the primary button's shape follows the record's
   status instead of showing every possible transition at once. */
const STATUS_ICONS = {
  published: PlayCircle,
  paused: PauseCircle,
  closed: XCircle,
  edit: Pencil,
  renew: CalendarClock,
  complete: Pencil,
};

const PRIMARY_STYLES = {
  primary: 'bg-[#146B5C] text-white hover:bg-[#0f5247]',
  outline: 'border border-[#D9D5CC] bg-white text-[#33404F] hover:bg-[#F7F5F2]',
  danger: 'border border-[#F3C7C1] bg-[#FDECEA] text-[#8E2A20] hover:bg-[#FBDDD9]',
};

const SECONDARY_STYLES = {
  outline: 'border border-[#D9D5CC] text-[#33404F] hover:bg-[#F7F5F2]',
  danger: 'border border-[#F3C7C1] text-[#8E2A20] hover:bg-[#FBDDD9]',
  primary: 'bg-[#146B5C] text-white hover:bg-[#0f5247]',
};

function formatDate(value) {
  if (!value) return '—';
  try {
    return new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
  } catch {
    return '—';
  }
}

export default function EmployerOpportunitiesPanel() {
  const navigate = useNavigate();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [actionId, setActionId] = useState(null);
  const [error, setError] = useState('');
  const [catalog, setCatalog] = useState({ types: [], fieldMetadata: {} });

  // The field catalog tells us whether a draft is complete enough to publish,
  // so the button can explain instead of letting the API refuse it.
  useEffect(() => {
    careerApi.getTypes()
      .then((result) => setCatalog({
        types: Array.isArray(result?.types) ? result.types : [],
        fieldMetadata: result?.field_metadata || {},
      }))
      .catch(() => setCatalog({ types: [], fieldMetadata: {} }));
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const result = await careerApi.getMyOpportunities();
      setItems(Array.isArray(result?.items) ? result.items : []);
    } catch (err) {
      setError(err?.message || 'Could not load your opportunities.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const setStatus = async (opportunity, action) => {
    const id = opportunity.ref_id || opportunity.id?.split(':')[1];
    if (!id) {
      toast.error('Could not determine this opportunity.');
      return;
    }
    if (action.blocked) {
      toast.error(action.blocked);
      return;
    }
    if (action.confirm && !window.confirm(action.confirm)) return;

    setActionId(`${id}-${action.key}`);
    try {
      if (action.intent === 'edit') {
        // Deadline/completion problems are fixed in the composer, not here.
        navigate(opportunityEditUrl(opportunity, id));
        return;
      }
      await careerApi.setOpportunityStatus(id, action.status, opportunity.kind);
      toast.success(`Opportunity ${statusLabel(action.status).toLowerCase()}.`);
      await load();
    } catch (err) {
      const fields = err?.data?.errors || err?.errors;
      const detail = fields
        ? Object.entries(fields).map(([key, value]) => `${key}: ${value}`).join(' · ')
        : err?.message;
      toast.error(detail || 'Could not update status.');
    } finally {
      setActionId(null);
    }
  };

  const counts = items.reduce(
    (acc, item) => {
      const status = item.status || 'draft';
      acc[status] = (acc[status] || 0) + 1;
      return acc;
    },
    { draft: 0, published: 0, paused: 0, closed: 0, expired: 0 },
  );

  return (
    <section className="mb-8 rounded-2xl border border-[#E8E7E3] bg-white shadow-sm" aria-labelledby="employer-ops-heading">
      <div className="border-b border-[#E8E7E3] px-5 py-4 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#6E84A3]">Unified opportunities</p>
            <h2 id="employer-ops-heading" className="mt-1 font-[var(--career-display)] text-xl text-[#0B1C3A] sm:text-2xl">
              All opportunity types
            </h2>
            <p className="mt-1 max-w-2xl text-sm leading-relaxed text-[#5D6370]">
              Jobs, internships, grants and other listings managed through the unified system. Use
              {' '}<strong>Create with AI</strong> to draft from text; publish, pause or close when your plans change.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={load}
              disabled={loading}
              className="inline-flex items-center gap-2 rounded-lg border border-[#D9D5CC] bg-white px-3 py-2 text-sm font-medium text-[#33404F] hover:bg-[#F7F5F2] disabled:opacity-50"
            >
              {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              Refresh
            </button>
            <Link
              to="/employer/opportunities/ai"
              className="inline-flex items-center gap-2 rounded-lg bg-[#0B1C3A] px-3 py-2 text-sm font-semibold text-white hover:bg-[#122a52]"
            >
              <Sparkles className="h-4 w-4" /> Create with AI
            </Link>
          </div>
        </div>
        {!loading && items.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2 text-xs text-[#5D6370]">
            <span className="rounded-full bg-[#EEF2F7] px-2.5 py-1">{counts.draft || 0} draft</span>
            <span className="rounded-full bg-[#E3F7F1] px-2.5 py-1">{counts.published || 0} published</span>
            <span className="rounded-full bg-[#FDF6EC] px-2.5 py-1">{counts.paused || 0} paused</span>
            <span className="rounded-full bg-[#FDECEA] px-2.5 py-1">{(counts.closed || 0) + (counts.expired || 0)} closed/expired</span>
          </div>
        )}
      </div>

      <div className="px-5 py-4 sm:px-6">
        {error && (
          <div className="mb-4 rounded-xl border border-[#F3C7C1] bg-[#FDECEA] px-4 py-3 text-sm text-[#8E2A20]">{error}</div>
        )}
        {loading && (
          <div className="flex items-center justify-center gap-2 py-10 text-sm text-[#5D6370]">
            <Loader2 className="h-5 w-5 animate-spin" /> Loading your opportunities…
          </div>
        )}
        {!loading && items.length === 0 && (
          <div className="rounded-xl border border-dashed border-[#D9D5CC] bg-[#FAFAF8] px-6 py-10 text-center">
            <p className="font-[var(--career-display)] text-lg text-[#0B1C3A]">No unified opportunities yet</p>
            <p className="mx-auto mt-2 max-w-md text-sm text-[#5D6370]">
              Create a job, internship, grant or other listing with AI assistance, then manage its lifecycle here.
            </p>
            <Link to="/employer/opportunities/ai" className="mt-4 inline-flex items-center gap-2 rounded-lg bg-[#0B1C3A] px-4 py-2 text-sm font-semibold text-white hover:bg-[#122a52]">
              <Sparkles className="h-4 w-4" /> Create with AI
            </Link>
          </div>
        )}
        {!loading && items.length > 0 && (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-[#E8E7E3] text-left text-sm">
              <thead>
                <tr className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#6E84A3]">
                  <th className="pb-3 pr-4 font-semibold">Opportunity</th>
                  <th className="pb-3 pr-4 font-semibold">Type</th>
                  <th className="pb-3 pr-4 font-semibold">Status</th>
                  <th className="pb-3 pr-4 font-semibold">Deadline</th>
                  <th className="pb-3 pr-4 font-semibold">Updated</th>
                  <th className="pb-3 font-semibold text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F0EEE9]">
                {items.map((item) => {
                  const status = item.status || 'draft';
                  const meta = statusMeta(status);
                  const id = item.ref_id || item.id?.split(':')[1];
                  const busy = actionId?.startsWith(`${id}-`);
                  const plan = statusActionPlan(item, {
                    missingFields: missingRequiredFields(item, catalog.types, catalog.fieldMetadata),
                  });
                  const { primary, secondary } = plan;
                  const PrimaryIcon = STATUS_ICONS[primary.key] || PlayCircle;
                  // "Edit" is already the primary action when the record needs
                  // completing or a new deadline; never show it twice.
                  const extras = secondary.filter((action) => !(action.key === 'edit' && primary.intent === 'edit'));
                  return (
                    <tr key={item.id || item.ref_id} className="align-top">
                      <td className="py-4 pr-4">
                        <div className="min-w-0 max-w-md">
                          <p className="font-medium text-[#0B1C3A]">{item.title || 'Untitled'}</p>
                          <p className="mt-0.5 text-xs text-[#5D6370]">
                            {item.apply?.mode === 'external' ? 'External apply' : 'Internal apply'}
                            {item.location?.display ? ` · ${item.location.display}` : ''}
                          </p>
                        </div>
                      </td>
                      <td className="py-4 pr-4 text-[#33404F]">
                        {OPPORTUNITY_TYPE_LABELS[item.opportunity_type] || item.opportunity_type || '—'}
                      </td>
                      <td className="py-4 pr-4">
                        <span
                          className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${meta.chip}`}
                          title={meta.hint}
                        >
                          {meta.label}
                        </span>
                        {plan.pastDeadline && status === 'published' && (
                          <p className="mt-1 text-[11px] text-[#8E2A20]">Deadline passed</p>
                        )}
                      </td>
                      <td className="py-4 pr-4 text-[#5D6370]">
                        <span className="inline-flex items-center gap-1"><Clock3 className="h-3.5 w-3.5" />{formatDate(item.deadline)}</span>
                      </td>
                      <td className="py-4 pr-4 text-[#5D6370]">{formatDate(item.posted_at || item.created_at)}</td>
                      <td className="py-4 text-right">
                        <div className="flex flex-wrap items-center justify-end gap-2">
                          {primary.intent === 'edit' ? (
                            <Link
                              to={opportunityEditUrl(item, id)}
                              title={primary.blocked || undefined}
                              className="inline-flex items-center gap-1 rounded-lg bg-[#146B5C] px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-[#0f5247]"
                            >
                              <PrimaryIcon className="h-3.5 w-3.5" /> {primary.label}
                            </Link>
                          ) : (
                            <button
                              type="button"
                              disabled={busy}
                              title={primary.blocked || primary.confirm || undefined}
                              onClick={() => setStatus(item, primary)}
                              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold disabled:opacity-50 ${PRIMARY_STYLES[primary.tone] || PRIMARY_STYLES.primary}`}
                            >
                              <PrimaryIcon className="h-3.5 w-3.5" /> {primary.label}
                            </button>
                          )}
                          {primary.intent !== 'edit' && (
                            <Link
                              to={opportunityEditUrl(item, id)}
                              className="inline-flex items-center gap-1 rounded-lg border border-[#D9D5CC] px-2.5 py-1.5 text-xs font-medium text-[#33404F] hover:bg-[#F7F5F2]"
                            >
                              <Pencil className="h-3.5 w-3.5" /> Edit
                            </Link>
                          )}
                          {status === 'published' && (
                            <Link
                              to={item.url || `/discover/${item.kind}/${id}`}
                              className="inline-flex items-center gap-1 rounded-lg border border-[#D9D5CC] px-2.5 py-1.5 text-xs font-medium text-[#33404F] hover:bg-[#F7F5F2]"
                            >
                              View <ArrowUpRight className="h-3.5 w-3.5" />
                            </Link>
                          )}
                          {extras.map((action) => {
                            const Icon = STATUS_ICONS[action.key] || PlayCircle;
                            return (
                              <button
                                key={action.key}
                                type="button"
                                disabled={busy}
                                onClick={() => setStatus(item, action)}
                                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-semibold disabled:opacity-50 ${SECONDARY_STYLES[action.tone] || SECONDARY_STYLES.outline}`}
                              >
                                <Icon className="h-3.5 w-3.5" /> {action.label}
                              </button>
                            );
                          })}
                          {busy && <Loader2 className="h-4 w-4 animate-spin text-[#5D6370]" />}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
