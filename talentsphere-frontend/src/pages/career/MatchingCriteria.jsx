import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ShieldCheck } from 'lucide-react';
import { careerApi } from '../../services/career';
import { ErrorState, Spinner } from '../../components/career/ui';

export default function MatchingCriteria() {
  const [criteria, setCriteria] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    careerApi.getCriteria().then(setCriteria).catch(setError);
  }, []);

  if (error) return <ErrorState error={error} />;
  if (!criteria) return <div className="flex justify-center py-24"><Spinner label="Loading matching rules…" /></div>;

  return (
    <div className="mx-auto max-w-[860px]">
      <p className="career-section-title mb-2">Transparency</p>
      <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A]">Exactly how your match score is calculated.</h1>
      <p className="mt-3 text-[15px] leading-relaxed text-[#5D6B7E]">
        Version {criteria.version}. This page is generated from the same rules the backend uses,
        so the explanation cannot drift from the implementation.
      </p>

      <section className="career-card mt-8 p-6">
        <h2 className="career-display text-2xl text-[#0B1C3A]">Relevance · 100 points</h2>
        <div className="mt-5 space-y-5">
          {criteria.criteria.map((criterion) => (
            <div key={criterion.key} className="border-b border-[#E3E1DC] pb-5 last:border-0 last:pb-0">
              <div className="flex items-center justify-between gap-3">
                <h3 className="font-semibold text-[#0B1C3A]">{criterion.label}</h3>
                <span className="career-chip career-chip-navy">{criterion.weight} points</span>
              </div>
              <p className="mt-2 text-sm leading-relaxed text-[#5D6B7E]">{criterion.description}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="career-card mt-6 p-6">
        <h2 className="career-display text-2xl text-[#0B1C3A]">Eligibility is checked separately</h2>
        <ul className="mt-4 list-disc space-y-2 pl-5 text-sm leading-relaxed text-[#33404F]">
          {criteria.eligibility_rules.map((rule) => <li key={rule}>{rule}</li>)}
        </ul>
        <div className="mt-5 space-y-3">
          {Object.entries(criteria.labels).map(([key, label]) => (
            <div key={key} className="rounded-xl bg-[#F1EFEB] p-4">
              <p className="text-sm font-semibold capitalize text-[#0B1C3A]">{key.replace(/_/g, ' ')}</p>
              <p className="mt-1 text-sm text-[#5D6B7E]">{label}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="career-card mt-6 bg-[#0B1C3A] p-6 text-white">
        <ShieldCheck size={24} className="text-[#3ECFB2]" />
        <h2 className="career-display mt-3 text-2xl">What a score cannot tell you</h2>
        <p className="mt-3 text-sm leading-relaxed text-[#B9C7DA]">
          A match score is a structured comparison between your profile and a listing. It does not measure
          an employer’s intentions, predict selection, or replace your own judgement about a role.
        </p>
        <Link to="/discover" className="career-btn career-btn-teal mt-5">Browse with these rules</Link>
      </section>
    </div>
  );
}
