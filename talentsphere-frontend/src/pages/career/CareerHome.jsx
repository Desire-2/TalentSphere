import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Circle, FileText, MessageSquareText, Search } from 'lucide-react';
import { toast } from 'sonner';
import { useAuthStore } from '../../stores/authStore';
import { careerApi, formatDate } from '../../services/career';
import {
  EligibilityBadge, EmptyState, ErrorState, OpportunityCard, Spinner, Stat, TextLink,
} from '../../components/career/ui';

export default function CareerHome() {
  const { user } = useAuthStore();
  const [dashboard, setDashboard] = useState(null);
  const [matches, setMatches] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [evaluating, setEvaluating] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [dashboardData, matchData] = await Promise.all([
        careerApi.getDashboard(),
        careerApi.getMatches(12),
      ]);
      setDashboard(dashboardData);
      setMatches(matchData);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const evaluate = async () => {
    setEvaluating(true);
    try {
      const data = await careerApi.getMatches(24);
      setMatches(data);
      toast.success(`Evaluated ${data.total_evaluated} open opportunities with ${data.criteria_version}.`);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setEvaluating(false);
    }
  };

  if (loading) {
    return <div className="flex justify-center py-24"><Spinner label="Building your career brief…" /></div>;
  }
  if (error) return <ErrorState error={error} onRetry={load} />;

  const completeness = dashboard?.profile_completeness;
  const recommended = matches?.recommended || [];
  const onboardingDone = dashboard?.onboarding?.completed;

  return (
    <div className="career-fade-in mx-auto max-w-[1200px]">
      <section className="mb-8">
        <p className="career-section-title mb-2">Your career brief</p>
        <h1 className="career-display max-w-3xl text-[34px] leading-[1.08] text-[#0B1C3A] md:text-[44px]">
          {user?.first_name ? `${user.first_name}, here is where your search stands.` : 'Here is where your search stands.'}
        </h1>
        <p className="mt-4 max-w-2xl text-[15px] leading-relaxed text-[#5D6B7E]">
          Matches are calculated from your profile with transparent rules, not guesses.
          A score describes relevance only — it never promises selection.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <Link to="/discover" className="career-btn career-btn-primary"><Search size={16} />Discover opportunities</Link>
          <Link to="/career/agent" className="career-btn career-btn-outline"><MessageSquareText size={16} />Ask the career agent</Link>
          <button type="button" className="career-btn career-btn-ghost" onClick={evaluate} disabled={evaluating}>
            {evaluating ? 'Evaluating…' : 'Re-evaluate my matches'}
          </button>
        </div>
      </section>

      {!onboardingDone && (
        <section className="career-card mb-8 flex flex-wrap items-center justify-between gap-4 border-[#B9E8DC] bg-[#E3F7F1] p-6">
          <div className="max-w-xl">
            <h2 className="career-display text-xl text-[#0B1C3A]">Set your direction in two minutes</h2>
            <p className="mt-2 text-sm leading-relaxed text-[#33404F]">
              Tell us the roles, opportunity types, locations and work modes you want. These preferences
              drive matching, the career agent and your development plan.
            </p>
          </div>
          <Link to="/career/onboarding" className="career-btn career-btn-primary">Set up my preferences<ArrowRight size={16} /></Link>
        </section>
      )}

      <section className="mb-8 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Evaluated" value={matches?.total_evaluated ?? 0} hint={`Matching rules ${matches?.criteria_version || 'v1.0'}`} to="/discover" />
        <Stat label="Active applications" value={dashboard?.applications?.active ?? 0} hint={`${dashboard?.applications?.total ?? 0} tracked in total`} to="/career/applications" />
        <Stat label="Saved" value={dashboard?.saved?.total ?? 0} hint="Opportunities on your shortlist" to="/career/saved" />
        <Stat label="Approved documents" value={dashboard?.documents?.approved ?? 0} hint={`${dashboard?.documents?.drafts ?? 0} drafts awaiting review`} to="/career/documents" />
      </section>

      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="space-y-6">
          <section>
            <div className="mb-4 flex items-center justify-between">
              <h2 className="career-display text-2xl text-[#0B1C3A]">Strongest matches</h2>
              <TextLink to="/discover">See all opportunities</TextLink>
            </div>
            {recommended.length === 0 ? (
              <EmptyState
                title="No recommendations yet"
                description="Complete your career profile and preferences, then evaluate your matches. Ineligible opportunities are never recommended to you."
                action={<Link to="/career/onboarding" className="career-btn career-btn-primary">Complete my preferences</Link>}
                icon={Search}
              />
            ) : (
              <div className="grid gap-4 md:grid-cols-2">
                {recommended.slice(0, 4).map((item) => (
                  <OpportunityCard key={item.id} item={item} onSaveChange={(saved, err) => err && toast.error(err.message)} />
                ))}
              </div>
            )}
          </section>

          <section className="career-card p-6">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="career-display text-xl text-[#0B1C3A]">Upcoming deadlines</h2>
              <CalendarIcon />
            </div>
            {dashboard?.upcoming_deadlines?.length ? (
              <ul className="divide-y divide-[#E3E1DC]">
                {dashboard.upcoming_deadlines.map((item) => (
                  <li key={`${item.kind}-${item.ref_id}`} className="flex items-center justify-between gap-4 py-3">
                    <div className="min-w-0">
                      <Link to={item.url} className="block truncate text-sm font-semibold text-[#0B1C3A] no-underline hover:underline">{item.title}</Link>
                      <p className="mt-0.5 truncate text-xs text-[#5D6B7E]">{item.organization?.name}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-3">
                      <EligibilityBadge status={item.eligibility} compact />
                      <span className={`career-chip ${item.days <= 7 ? 'career-chip-orange' : ''}`}>{item.days}d · {formatDate(item.deadline, { year: undefined })}</span>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-[#5D6B7E]">Deadlines will appear here after your matches are evaluated.</p>
            )}
          </section>
        </div>

        <aside className="space-y-6">
          <section className="career-card p-6">
            <div className="flex items-baseline justify-between">
              <h2 className="career-display text-xl text-[#0B1C3A]">Profile strength</h2>
              <span className="career-display text-2xl text-[#0B1C3A]">{completeness?.percent ?? 0}%</span>
            </div>
            <div className="mt-4 h-2 overflow-hidden rounded-full bg-[#E8E6E1]">
              <div className="h-full rounded-full bg-[#3ECFB2]" style={{ width: `${completeness?.percent ?? 0}%` }} />
            </div>
            <ul className="mt-5 space-y-2.5">
              {completeness?.checks?.map((check) => (
                <li key={check.label} className="flex items-center gap-2 text-sm text-[#33404F]">
                  {check.complete ? <CheckCircle2 size={16} className="text-[#1F9C86]" /> : <Circle size={16} className="text-[#B9B4AB]" />}
                  <span className={check.complete ? '' : 'text-[#5D6B7E]'}>{check.label}</span>
                </li>
              ))}
            </ul>
            <Link to="/career/profile" className="career-btn career-btn-outline mt-5 w-full">Improve my profile</Link>
          </section>

          <section className="career-card bg-[#0B1C3A] p-6 text-white">
            <h2 className="career-display text-xl">How matching works</h2>
            <p className="mt-3 text-sm leading-relaxed text-[#B9C7DA]">
              Six weighted criteria produce a 0–100 relevance score. Mandatory requirements are checked
              separately, so a high score can never hide an eligibility problem.
            </p>
            <ul className="mt-4 space-y-2 text-sm text-[#D7E1EE]">
              <li>Skills overlap · 40 points</li>
              <li>Role alignment · 20 points</li>
              <li>Experience · 15 points</li>
              <li>Location · 10 points</li>
              <li>Compensation · 10 points</li>
              <li>Freshness · 5 points</li>
            </ul>
            <Link to="/career/matching" className="mt-5 inline-flex items-center gap-1.5 text-sm font-semibold text-[#3ECFB2] no-underline hover:underline">
              Read the full criteria<ArrowRight size={15} />
            </Link>
          </section>

          <section className="career-card p-6">
            <h2 className="career-display text-xl text-[#0B1C3A]">Next best action</h2>
            <p className="mt-2 text-sm leading-relaxed text-[#5D6B7E]">
              Tailor a CV and cover letter for one strong match. Nothing is sent until you approve it.
            </p>
            <Link to="/career/documents" className="career-btn career-btn-teal mt-4 w-full"><FileText size={16} />Open document studio</Link>
          </section>
        </aside>
      </div>
    </div>
  );
}

function CalendarIcon() {
  return <span className="career-chip career-chip-teal">Live data</span>;
}
