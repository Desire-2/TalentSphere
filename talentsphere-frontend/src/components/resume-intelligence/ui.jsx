import { useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, Clock, FileText, Loader2 } from 'lucide-react';

export function RiSpinner({ label = 'Loading…' }) {
  return (
    <div className="ri-row" style={{ color: '#5D6B7E', padding: '18px 0' }}>
      <span className="ri-spinner" aria-hidden="true" />
      <span className="ri-small">{label}</span>
    </div>
  );
}

export function RiError({ error, onRetry }) {
  const message = error?.message || 'Something went wrong.';
  return (
    <div className="ri-danger" role="alert">
      <div className="ri-row-between">
        <div className="ri-row" style={{ alignItems: 'flex-start' }}>
          <AlertCircle size={16} style={{ marginTop: 2, flexShrink: 0 }} />
          <div>{message}</div>
        </div>
        {onRetry && <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={onRetry}>Try again</button>}
      </div>
    </div>
  );
}

export function RiEmpty({ title, description, action }) {
  return (
    <div className="ri-empty">
      <FileText size={22} style={{ color: '#8FA3BE', margin: '0 auto 10px' }} />
      <h3>{title}</h3>
      <p>{description}</p>
      {action && <div style={{ marginTop: 14 }}>{action}</div>}
    </div>
  );
}

export function RiScoreRing({ score = 0, size = 88 }) {
  const safe = Math.max(0, Math.min(100, Number(score) || 0));
  const color = safe >= 75 ? '#1F9C86' : safe >= 50 ? '#F07C2E' : '#D9534F';
  return (
    <div className="ri-score-ring" style={{ width: size, height: size, borderColor: color + '33' }}>
      <strong style={{ color }}>{Math.round(safe)}</strong>
      <span>/ 100</span>
    </div>
  );
}

export function RiBar({ value = 0, max = 100, tone }) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (Number(value) / Number(max)) * 100)) : 0;
  const cls = tone === 'bad' ? 'is-bad' : tone === 'warn' ? 'is-warn' : '';
  return <div className={`ri-bar ${cls}`}><span style={{ width: `${pct}%` }} /></div>;
}

export function formatRiDate(value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function formatRiShortDate(value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

export function toneForScore(score) {
  if (score >= 75) return 'good';
  if (score >= 50) return 'warn';
  return 'bad';
}

export function scoreToneClass(score) {
  if (score >= 75) return '';
  if (score >= 50) return 'is-warn';
  return 'is-bad';
}

export function StatusPill({ status }) {
  const s = String(status || '').toLowerCase();
  const map = {
    active: 'ri-pill-green', ready: 'ri-pill-green', completed: 'ri-pill-green', accepted: 'ri-pill-green',
    pending: 'ri-pill-orange', review: 'ri-pill-orange', running: 'ri-pill-orange', draft: 'ri-pill-orange',
    failed: 'ri-pill-red', rejected: 'ri-pill-red', error: 'ri-pill-red',
  };
  return <span className={`ri-pill ${map[s] || ''}`}>{status || 'unknown'}</span>;
}

export function useAsync(asyncFn, deps = [], { immediate = true } = {}) {
  const [state, setState] = useState({ loading: immediate, error: null, data: null });
  const run = async (...args) => {
    setState((s) => ({ ...s, loading: true, error: null }));
    try {
      const data = await asyncFn(...args);
      setState({ loading: false, error: null, data });
      return data;
    } catch (error) {
      setState({ loading: false, error, data: null });
      throw error;
    }
  };
  useEffect(() => { if (immediate) run(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, deps);
  return { ...state, run, setData: (data) => setState((s) => ({ ...s, data })) };
}

export function downloadBlobLocal(blob, filename) {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  window.URL.revokeObjectURL(url);
}

export function confidenceLabel(value) {
  const n = Number(value || 0);
  if (n >= 0.8) return { label: 'High confidence', tone: 'ri-pill-green' };
  if (n >= 0.55) return { label: 'Needs review', tone: 'ri-pill-orange' };
  return { label: 'Low confidence', tone: 'ri-pill-red' };
}
