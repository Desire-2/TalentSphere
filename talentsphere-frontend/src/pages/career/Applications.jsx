import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, BriefcaseBusiness, Search } from 'lucide-react';
import { APPLICATION_STATUS_LABELS, careerApi, formatDate } from '../../services/career';
import { EmptyState, ErrorState, Spinner, Stat } from '../../components/career/ui';

const STATUS_FILTERS = [
  ['', 'All'],
  ['preparing', 'In preparation'],
  ['submitted', 'Submitted'],
  ['under_review', 'Under review'],
  ['interview', 'Interviews'],
  ['offer', 'Offers'],
  ['rejected', 'Closed'],
];

function statusStyle(status) {
  if (['offer', 'accepted', 'shortlisted'].includes(status)) return 'career-chip-teal';
  if (['rejected', 'withdrawn'].includes(status)) return 'career-chip-danger';
  if (['interview', 'assessment', 'under_review'].includes(status)) return 'career-chip-orange';
  return 'career-chip-navy';
}

export default function Applications() {
  const [data, setData] = useState(null);
  const [stats, setStats] = useState(null);
  const [status, setStatus] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async (currentStatus = status) => {
    setLoading(true);
    setError(null);
    try {
      const [list, summary] = await Promise.all([
        careerApi.getApplications(currentStatus ? { status: currentStatus } : {}),
        careerApi.getApplicationStats(),
      ]);
      setData(list);
      setStats(summary.stats);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [status]);

  useEffect(() => { load(''); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const filter = (value) => {
    setStatus(value);
    load(value);
  };

  return (
    <div className="mx-auto max-w-[1100px]">
      <p className="career-section-title mb-2">Application tracker</p>
      <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A]">Every application, with its real status.</h1>
      <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-[#5D6B7E]">
        Drafts, approved documents and submissions are separate. Status changes come from your actions or the employer’s
        recorded decision — never from an assumption by the AI.
      </p>

      {stats && (
        <div className="mb-8 mt-7 grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Stat label="Tracked" value={stats.total} />
          <Stat label="Active" value={stats.active} />
          <Stat label="In preparation" value={stats.drafts} />
          <Stat label="Interviews" value={stats.interviews} hint={`${stats.offers} offers or accepted`} />
        </div>
      )}

      <div className="mb-5 flex flex-wrap gap-2">
        {STATUS_FILTERS.map(([value, label]) => (
          <button key={value} type="button" className={`career-chip !px-4 !py-2 ${status === value ? 'career-chip-navy' : 'career-chip-outline'}`} onClick={() => filter(value)}>
            {label}
          </button>
        ))}
      </div>

      {loading && <div className="flex justify-center py-20"><Spinner label="Loading your applications…" /></div>}
      {error && <ErrorState error={error} onRetry={() => load(status)} />}
      {!loading && !error && data?.items?.length === 0 && (
        <EmptyState
          title={status ? 'No applications in this stage' : 'No applications yet'}
          description="Open an opportunity and choose “Prepare my application”. You can draft documents first and submit only when you are ready."
          action={<Link to="/discover" className="career-btn career-btn-primary"><Search size={16} />Find an opportunity</Link>}
          icon={BriefcaseBusiness}
        />
      )}

      <div className="space-y-3">
        {data?.items?.map((application) => (
          <Link
            key={`${application.kind}-${application.id}`}
            to={`/career/applications/${application.kind}/${application.id}`}
            className="career-card career-card-hover flex flex-wrap items-center justify-between gap-4 p-5 no-underline"
          >
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`career-chip ${statusStyle(application.status)}`}>{application.status_label}</span>
                {application.channel === 'external_self_reported' && <span className="career-chip career-chip-outline">Self-reported external</span>}
              </div>
              <h2 className="career-display mt-2.5 text-xl text-[#0B1C3A]">{application.opportunity.title}</h2>
              <p className="mt-1 text-sm text-[#5D6B7E]">{application.opportunity.organization?.name}</p>
            </div>
            <div className="flex items-center gap-5 text-right">
              <div>
                <p className="text-xs text-[#5D6B7E]">Updated</p>
                <p className="text-sm font-semibold text-[#0B1C3A]">{formatDate(application.updated_at)}</p>
                {application.opportunity.deadline && <p className="mt-1 text-xs text-[#5D6B7E]">Deadline {formatDate(application.opportunity.deadline)}</p>}
              </div>
              <ArrowRight size={18} className="text-[#5D6B7E]" />
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}
