import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowUpRight, CheckCircle2, Clock3, ExternalLink, Loader2, PauseCircle,
  Pencil, RefreshCw, ShieldCheck, XCircle,
} from 'lucide-react';
import { toast } from 'sonner';
import { careerApi, OPPORTUNITY_TYPE_LABELS } from '../../services/career';
import {
  missingRequiredFields, opportunityEditUrl, statusActionPlan, statusMeta,
} from '../../components/career/opportunityStatus';

/* Admin buttons reuse the employer action model, so a paused listing offers
   "Resume" rather than a generic "Publish", and a listing past its deadline is
   never offered a publish that the API would refuse. */
const ADMIN_PRIMARY_STYLES = {
  primary: 'career-btn career-btn-sm career-btn-teal',
  outline: 'career-btn career-btn-sm career-btn-outline',
  danger: 'career-btn career-btn-sm career-btn-outline !text-[#8E2A20]',
};

const ADMIN_STATUS_ICONS = {
  published: CheckCircle2,
  paused: PauseCircle,
  closed: XCircle,
  edit: Pencil,
  renew: Clock3,
  complete: Pencil,
};

export default function AdminOpportunityReview() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState('all');
  const [pending, setPending] = useState(null);
  const [note, setNote] = useState('');
  const [catalog, setCatalog] = useState({ types: [], fieldMetadata: {} });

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
    try {
      const result = await careerApi.adminOpportunityQueue();
      setItems(Array.isArray(result?.items) ? result.items : []);
    } catch (err) {
      toast.error(err?.message || 'Could not load the opportunity queue.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const updateStatus = async (item, action) => {
    const status = typeof action === 'string' ? action : action.status;
    if (action?.blocked) {
      toast.error(action.blocked);
      return;
    }
    if (status !== 'published' && !note.trim()) {
      toast.error('Add a short note so the decision is auditable.');
      return;
    }
    setPending(`${item.kind}-${item.ref_id}-${status}`);
    try {
      await careerApi.adminSetOpportunityStatus(item.kind, item.ref_id, status, note.trim());
      toast.success(`${item.title || 'Opportunity'} ${status}. Recorded in the audit trail.`);
      setNote('');
      await load();
    } catch (err) {
      toast.error(err?.message || 'Could not update this opportunity.');
    } finally {
      setPending(null);
    }
  };

  const visible = items.filter((item) => filter === 'all' || (item.status || 'draft') === filter);
  const counts = items.reduce((acc, item) => {
    const status = item.status || 'draft';
    acc[status] = (acc[status] || 0) + 1;
    return acc;
  }, {});

  return (
    <div className="mx-auto max-w-[1200px] px-4 py-8 sm:px-6 lg:px-8">
      <header className="mb-7 flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="career-section-title mb-2">Administration</p>
          <h1 className="career-display text-[32px] leading-tight text-[#0B1C3A]">Opportunity review</h1>
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-[#5D6370]">
            Check the unified directory, pause or close a listing, and record a reason. Every decision is written to
            the audit trail with your admin identity.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={load} disabled={loading}>
            {loading ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />}Refresh
          </button>
          <Link to="/admin/reports" className="career-btn career-btn-outline career-btn-sm">
            Candidate reports <ArrowUpRight size={15} />
          </Link>
          <Link to="/admin/jobs-enhanced" className="career-btn career-btn-outline career-btn-sm">
            Legacy job tools
          </Link>
          <Link to="/admin/scholarships" className="career-btn career-btn-outline career-btn-sm">
            Legacy scholarship tools
          </Link>
          <Link to="/discover" className="career-btn career-btn-primary career-btn-sm">
            Public directory <ArrowUpRight size={15} />
          </Link>
        </div>
      </header>

      <div className="career-card mb-5 flex flex-wrap items-center gap-2 p-4">
        {['all', 'published', 'draft', 'paused', 'closed'].map((value) => (
          <button
            key={value}
            type="button"
            className={`career-chip !px-4 !py-2 ${filter === value ? 'career-chip-navy' : 'career-chip-outline'}`}
            onClick={() => setFilter(value)}
          >
            {value === 'all' ? 'All' : value[0].toUpperCase() + value.slice(1)}
            {value === 'all' ? ` ${items.length}` : ` ${counts[value] || 0}`}
          </button>
        ))}
        <label className="ml-auto flex w-full items-center gap-2 text-xs text-[#5D6370] sm:w-auto" htmlFor="admin-note">
          Decision note
          <input
            id="admin-note"
            className="career-input !w-full sm:!w-64"
            placeholder="Required for pause / close"
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
      </div>

      {loading && <div className="flex justify-center py-20"><Spinner /></div>}
      {!loading && visible.length === 0 && (
        <div className="career-card p-10 text-center text-sm text-[#5D6370]">No opportunities in this view.</div>
      )}
      {!loading && visible.length > 0 && (
        <div className="space-y-3">
          {visible.map((item) => {
            const status = item.status || 'draft';
            const meta = statusMeta(status);
            const busy = pending?.startsWith(`${item.kind}-${item.ref_id}-`);
            const plan = statusActionPlan(item, {
              missingFields: missingRequiredFields(item, catalog.types, catalog.fieldMetadata),
            });
            const { primary, secondary } = plan;
            const PrimaryIcon = ADMIN_STATUS_ICONS[primary.key] || CheckCircle2;
            const extras = secondary.filter((action) => !(action.key === 'edit' && primary.intent === 'edit'));
            return (
              <article key={item.id} className="career-card flex flex-col gap-4 p-5 lg:flex-row lg:items-center lg:justify-between">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="career-chip career-chip-outline">
                      {OPPORTUNITY_TYPE_LABELS[item.opportunity_type] || item.opportunity_type_label || 'Opportunity'}
                    </span>
                    <span
                      className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${meta.chip}`}
                      title={meta.hint}
                    >
                      {meta.label}
                    </span>
                    {item.source?.verified ? (
                      <span className="career-chip career-chip-teal"><ShieldCheck size={12} className="mr-1" />Verified</span>
                    ) : null}
                  </div>
                  <h2 className="career-display mt-2 text-lg font-semibold text-[#0B1C3A]">{item.title}</h2>
                  <p className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#5D6370]">
                    <span>{item.organization?.name || 'AfriTech Bridge'}</span>
                    <span className="inline-flex items-center gap-1"><Clock3 size={13} />{item.deadline || 'No deadline'}</span>
                    <span>{item.apply?.mode === 'external' ? 'External application' : 'Internal application'}</span>
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {plan.primary.intent === 'edit' ? (
                    <Link
                      to={opportunityEditUrl(item, item.ref_id, { role: 'admin' })}
                      title={plan.primary.blocked || undefined}
                      className={ADMIN_PRIMARY_STYLES[plan.primary.tone] || ADMIN_PRIMARY_STYLES.primary}
                    >
                      <PrimaryIcon size={15} />{plan.primary.label}
                    </Link>
                  ) : (
                    <button
                      type="button"
                      disabled={Boolean(busy)}
                      title={plan.primary.blocked || undefined}
                      onClick={() => updateStatus(item, plan.primary)}
                      className={ADMIN_PRIMARY_STYLES[plan.primary.tone] || ADMIN_PRIMARY_STYLES.primary}
                    >
                      <PrimaryIcon size={15} />{plan.primary.label}
                    </button>
                  )}
                  {plan.primary.intent !== 'edit' && (
                    <Link
                      to={opportunityEditUrl(item, item.ref_id, { role: 'admin' })}
                      className="career-btn career-btn-sm career-btn-outline"
                    >
                      <Pencil size={15} />Edit
                    </Link>
                  )}
                  {extras.map((action) => {
                    const Icon = ADMIN_STATUS_ICONS[action.key] || CheckCircle2;
                    return (
                      <button
                        key={action.key}
                        type="button"
                        disabled={Boolean(busy)}
                        onClick={() => updateStatus(item, action)}
                        className={ADMIN_PRIMARY_STYLES[action.tone] || ADMIN_PRIMARY_STYLES.outline}
                      >
                        <Icon size={15} />{action.label}
                      </button>
                    );
                  })}
                  <Link to={item.url || `/discover/${item.kind}/${item.ref_id}`} className="career-btn career-btn-sm career-btn-ghost">
                    <ExternalLink size={15} />View
                  </Link>
                  {busy && <Loader2 size={16} className="animate-spin text-[#5D6370]" />}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}

function Spinner() {
  return <Loader2 className="h-7 w-7 animate-spin text-[#146B5C]" />;
}
