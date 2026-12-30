import { createElement, useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  AlertCircle, ArrowRight, Bookmark, BookmarkCheck, Building2,
  CalendarDays, Clock3, ExternalLink, Loader2, MapPin, X,
} from 'lucide-react';
import {
  careerApi, deadlineLabel, ELIGIBILITY_LABELS, formatDate,
} from '../../services/career';
import { toUserMessage } from '../../utils/errors';
import { useAuthStore } from '../../stores/authStore';
import { ShareOpportunity } from './ShareOpportunity';
import { applyModeLabel, opportunityFacts } from './presentation';

export { ShareOpportunity };

export function BrandLogo({ dark = false, compact = false }) {
  return (
    <Link to="/" className="inline-flex items-center gap-2.5 no-underline" aria-label="AfriTech Bridge home">
      <img
        src="/logo-192.png"
        alt="AfriTech Bridge logo"
        className="h-9 w-9 object-contain"
        width="36"
        height="36"
      />
      {!compact && (
        <span className={`career-display text-[17px] leading-none ${dark ? 'text-white' : 'text-[#0B1C3A]'}`}>
          AfriTech<span className="text-[#3ECFB2]">Bridge</span>
        </span>
      )}
    </Link>
  );
}

export function Spinner({ label = 'Loading' }) {
  return (
    <div className="flex items-center gap-2 text-sm text-[#5D6B7E]" role="status">
      <Loader2 size={16} className="animate-spin" />
      <span>{label}</span>
    </div>
  );
}

export function PageHeader({ eyebrow, title, description, actions }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-2xl">
        {eyebrow && <p className="career-section-title mb-2">{eyebrow}</p>}
        <h1 className="career-display text-[32px] leading-[1.1] text-[#0B1C3A] md:text-[38px]">{title}</h1>
        {description && <p className="mt-3 text-[15px] leading-relaxed text-[#5D6B7E]">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({ title, description, action, icon }) {
  return (
    <div className="career-card flex flex-col items-center px-6 py-14 text-center">
      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-[#E3F7F1] text-[#1F9C86]">
        {createElement(icon || AlertCircle, { size: 22 })}
      </div>
      <h3 className="career-display text-xl text-[#0B1C3A]">{title}</h3>
      {description && <p className="mt-2 max-w-md text-sm leading-relaxed text-[#5D6B7E]">{description}</p>}
      {action && <div className="mt-6">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }) {
  return (
    <div className="career-card border-[#F3C7C1] bg-[#FDECEA] px-5 py-4 text-sm text-[#B42318]">
      <div className="flex items-start gap-3">
        <AlertCircle size={18} className="mt-0.5 shrink-0" />
        <div className="flex-1">
          <p className="font-semibold">Something went wrong</p>
          <p className="mt-1 leading-relaxed">{toUserMessage(error)}</p>
          {error?.data?.errors && (
            <ul className="mt-2 list-disc pl-5">
              {Object.entries(error.data.errors).map(([field, message]) => (
                <li key={field}><strong>{field}:</strong> {message}</li>
              ))}
            </ul>
          )}
        </div>
        {onRetry && <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={onRetry}>Retry</button>}
      </div>
    </div>
  );
}

export function EligibilityBadge({ status, compact = false }) {
  const value = status || 'unknown';
  const styles = {
    eligible: 'career-chip-teal',
    needs_confirmation: 'career-chip-orange',
    ineligible: 'career-chip-danger',
    unknown: 'career-chip',
  };
  return (
    <span className={`career-chip ${styles[value] || 'career-chip'}`} title={ELIGIBILITY_LABELS[value]}>
      {compact ? ELIGIBILITY_LABELS[value] || 'Not evaluated' : `Eligibility: ${ELIGIBILITY_LABELS[value] || 'not evaluated'}`}
    </span>
  );
}

export function MatchScore({ match, size = 'md' }) {
  if (!match) return null;
  const ineligible = match.eligibility_status === 'ineligible';
  const unknown = !match.eligibility_status || match.eligibility_status === 'unknown';
  return (
    <div className="flex items-center gap-2">
      <div
        className={`career-match-ring ${ineligible ? 'is-ineligible' : ''} ${unknown ? 'is-unknown' : ''}`}
        style={size === 'sm' ? { width: 42, height: 42, fontSize: 13 } : undefined}
        aria-label={`${match.score}% relevance score`}
      >
        <span>{match.score}%</span>
      </div>
    </div>
  );
}

export function OpportunityFacts({ item, limit = 3 }) {
  const facts = opportunityFacts(item, limit);
  if (!facts.length) return null;
  return (
    <dl className="mt-4 flex flex-wrap gap-x-5 gap-y-2 border-t border-[#EDEBE7] pt-3">
      {facts.map((fact) => (
        <div key={fact.label} className="min-w-0">
          <dt className="text-[10px] font-semibold uppercase tracking-[0.11em] text-[#8A919C]">{fact.label}</dt>
          <dd className="mt-0.5 truncate text-[13px] font-medium text-[#33404F]">{fact.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function ApplyModeBadge({ item }) {
  const external = item?.apply?.mode === 'external';
  return (
    <span className={`career-chip ${external ? 'career-chip-outline' : 'career-chip-teal'}`}>
      {external ? <ExternalLink size={12} className="mr-1" /> : null}
      {applyModeLabel(item)}
    </span>
  );
}

export function DeadlineBadge({ item }) {
  const days = item?.days_until_deadline;
  const urgent = typeof days === 'number' && days >= 0 && days <= 7;
  return (
    <span className={`inline-flex items-center gap-1.5 ${urgent ? 'font-semibold text-[#A04E12]' : ''}`}>
      <Clock3 size={14} className="shrink-0" />
      {deadlineLabel(item)}
    </span>
  );
}

export function SaveButton({ item, onChange, small = false }) {
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(Boolean(item.saved));
  const navigate = useNavigate();
  const location = useLocation();
  const { isAuthenticated } = useAuthStore();

  useEffect(() => setSaved(Boolean(item.saved)), [item.saved]);

  const toggle = async (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (!isAuthenticated) {
      navigate('/login', { state: { from: { pathname: location.pathname, search: location.search } } });
      return;
    }
    setSaving(true);
    try {
      if (saved) {
        await careerApi.unsaveOpportunity(item.kind, item.ref_id);
      } else {
        await careerApi.saveOpportunity(item.kind, item.ref_id);
      }
      setSaved(!saved);
      onChange?.(!saved);
    } catch (error) {
      onChange?.(null, error);
    } finally {
      setSaving(false);
    }
  };

  return (
    <button
      type="button"
      onClick={toggle}
      disabled={saving}
      className={`career-btn ${small ? 'career-btn-sm' : ''} ${saved ? 'career-btn-teal' : 'career-btn-outline'}`}
      aria-pressed={saved}
      aria-label={saved ? 'Remove from saved opportunities' : 'Save opportunity'}
    >
      {saved ? <BookmarkCheck size={15} /> : <Bookmark size={15} />}
      {saved ? 'Saved' : 'Save'}
    </button>
  );
}

export function OpportunityCard({ item, onSaveChange, footer }) {
  const organisation = item.organization?.name || 'Organisation not listed';
  return (
    <article className="career-card career-card-hover flex h-full flex-col p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <span className="career-chip career-chip-navy">{item.opportunity_type_label}</span>
          <Link to={item.url} className="mt-3 block no-underline">
            <h3 className="career-display text-[19px] leading-snug text-[#0B1C3A] hover:underline">{item.title}</h3>
          </Link>
          <p className="mt-1.5 flex items-center gap-1.5 text-sm text-[#5D6B7E]">
            <Building2 size={14} className="shrink-0" />
            <span className="truncate">{organisation}</span>
            {item.organization?.is_verified && <span className="career-chip career-chip-teal !px-2 !py-0.5 text-[10px]">Verified</span>}
          </p>
        </div>
        {item.match && <MatchScore match={item.match} size="sm" />}
      </div>

      <div className="mt-4 flex flex-wrap gap-x-4 gap-y-2 text-[13px] text-[#5D6B7E]">
        <span className="inline-flex items-center gap-1.5"><MapPin size={14} />{item.location?.display}</span>
        <span className="inline-flex items-center gap-1.5"><CalendarDays size={14} /><DeadlineBadge item={item} /></span>
      </div>

      {item.summary && <p className="mt-3 line-clamp-2 text-sm leading-relaxed text-[#5D6B7E]">{item.summary}</p>}
      <OpportunityFacts item={item} />

      {item.match?.missing_requirements?.length > 0 && (
        <p className="mt-3 rounded-lg bg-[#FDECEA] px-3 py-2 text-xs leading-relaxed text-[#B42318]">
          {item.match.missing_requirements[0]}
        </p>
      )}

      <div className="mt-auto flex items-center justify-between gap-2 pt-5">
        <div className="flex flex-wrap gap-2">
          {item.match && <EligibilityBadge status={item.match.eligibility_status} compact />}
          <ApplyModeBadge item={item} />
        </div>
        <div className="flex items-center gap-2">
          <ShareOpportunity item={item} compact />
          <SaveButton item={item} small onChange={onSaveChange} />
        </div>
      </div>
      {footer}
    </article>
  );
}

export function Modal({ open, onClose, title, children, wide = false }) {
  useEffect(() => {
    if (!open) return undefined;
    const handler = (event) => { if (event.key === 'Escape') onClose?.(); };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[90] flex items-end justify-center bg-[#0B1C3A]/45 p-0 sm:items-center sm:p-6" role="dialog" aria-modal="true" aria-label={title}>
      <button type="button" aria-label="Close dialog" className="absolute inset-0 cursor-default" onClick={onClose} />
      <div className={`relative max-h-[92vh] w-full overflow-auto rounded-t-2xl bg-[#F7F5F2] p-6 shadow-xl sm:rounded-2xl ${wide ? 'sm:max-w-4xl' : 'sm:max-w-lg'}`}>
        <div className="mb-5 flex items-start justify-between gap-4">
          <h2 className="career-display text-2xl text-[#0B1C3A]">{title}</h2>
          <button type="button" onClick={onClose} className="career-btn career-btn-ghost career-btn-sm" aria-label="Close">
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Stat({ label, value, hint, to }) {
  const content = (
    <div className="career-card h-full p-5">
      <p className="career-section-title">{label}</p>
      <p className="career-display mt-3 text-[34px] leading-none text-[#0B1C3A]">{value}</p>
      {hint && <p className="mt-2 text-xs leading-relaxed text-[#5D6B7E]">{hint}</p>}
    </div>
  );
  return to ? <Link to={to} className="block no-underline transition hover:-translate-y-0.5">{content}</Link> : content;
}

export function TextLink({ to, children }) {
  return (
    <Link to={to} className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#0B1C3A] no-underline hover:gap-2.5 hover:text-[#1F9C86]">
      {children}<ArrowRight size={15} />
    </Link>
  );
}

export function DefinitionList({ items }) {
  return (
    <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
      {items.filter((item) => item.value !== undefined && item.value !== null && item.value !== '').map((item) => (
        <div key={item.label}>
          <dt className="career-section-title !text-[11px]">{item.label}</dt>
          <dd className="mt-1 text-sm text-[#122033]">{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function PostedDate({ value }) {
  return <span className="text-xs text-[#5D6B7E]">Listed {formatDate(value)}</span>;
}
