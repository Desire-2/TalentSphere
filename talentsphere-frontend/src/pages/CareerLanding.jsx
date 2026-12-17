import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight, ArrowUpRight, CheckCircle2, FileText, ListChecks, MessageSquareText,
  Search, ShieldCheck,
} from 'lucide-react';
import { careerApi } from '../services/career';
import { OpportunityCard, Spinner } from '../components/career/ui';

const PROCESS = [
  {
    step: '01',
    title: 'Tell us what fits your life',
    text: 'Target roles, 16 opportunity types, locations, work modes, compensation and the obstacles in your way. Your answers stay editable.',
  },
  {
    step: '02',
    title: 'See the match — and the reason',
    text: 'Six weighted criteria produce a 0–100 relevance score. Mandatory requirements are checked separately, so a strong score never hides an eligibility problem.',
  },
  {
    step: '03',
    title: 'Prepare documents from real facts',
    text: 'Generate a tailored CV and cover letter from your actual profile. Edit, preview and approve them yourself. Drafts are never submitted.',
  },
  {
    step: '04',
    title: 'Apply, track, and keep growing',
    text: 'Submit inside the platform where supported, record external applications honestly, follow every status change, and close the skill gaps your matches reveal.',
  },
];

const FEATURES = [
  {
    icon: MessageSquareText,
    title: 'An agent with a workspace, not a chat toy',
    text: 'Ask for matches, explanations, documents or application status. The right-hand workspace changes to show the actual records behind every answer.',
  },
  {
    icon: ListChecks,
    title: 'Matching you can interrogate',
    text: 'Every point has a name, a weight and evidence. Ineligible means ineligible — the agent will not talk you into an application you cannot make.',
  },
  {
    icon: FileText,
    title: 'A document studio with approval gates',
    text: 'Versioned CVs, cover letters and statements, generated only from your profile facts. Approval is explicit, and editing resets it so stale documents are never sent.',
  },
  {
    icon: ShieldCheck,
    title: 'Honest application tracking',
    text: 'Internal submissions, self-reported external applications and employer decisions are labelled differently. Nothing claims success on your behalf.',
  },
];

const TYPE_PREVIEW = [
  'Full-time jobs', 'Part-time jobs', 'Remote work', 'Internships',
  'Graduate programmes', 'Scholarships', 'Fellowships', 'Grants',
  'Competitions', 'Hackathons', 'Volunteering', 'Apprenticeships',
  'Freelance', 'Professional training', 'Entrepreneurship', 'Research',
];

export default function CareerLanding() {
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    careerApi.discover({ per_page: 3 })
      .then(setData)
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, []);

  const search = (event) => {
    event.preventDefault();
    navigate(`/discover${query.trim() ? `?q=${encodeURIComponent(query.trim())}` : ''}`);
  };

  return (
    <div className="career-root -mt-px">
      {/* Hero */}
      <section className="border-b border-[#E3E1DC]">
        <div className="career-shell grid gap-12 py-16 lg:grid-cols-[1.05fr_.95fr] lg:items-center lg:py-24">
          <div>
            <span className="career-chip career-chip-teal">AI career agent · built for African talent</span>
            <h1 className="career-display mt-6 text-[44px] leading-[1.02] text-[#0B1C3A] sm:text-[58px] lg:text-[66px]">
              Find the opportunity.<br />
              <span className="text-[#1F9C86]">Prove you belong there.</span>
            </h1>
            <p className="mt-6 max-w-xl text-[17px] leading-relaxed text-[#5D6B7E]">
              AfriTech Bridge matches you with jobs, scholarships, fellowships and programmes,
              explains the fit in plain language, and helps you prepare an application grounded in your real experience.
            </p>
            <form onSubmit={search} className="career-card mt-8 flex max-w-xl flex-col gap-2 p-2 sm:flex-row">
              <div className="relative flex-1">
                <Search size={18} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#5D6B7E]" />
                <input
                  className="career-input !border-0 !pl-11 !shadow-none"
                  placeholder="Try “remote Python internship” or “STEM scholarship”"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  aria-label="What are you looking for?"
                />
              </div>
              <button type="submit" className="career-btn career-btn-primary !px-6 !py-3">Search<ArrowRight size={16} /></button>
            </form>
            <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-[#5D6B7E]">
              <span className="inline-flex items-center gap-1.5"><CheckCircle2 size={16} className="text-[#1F9C86]" />Explainable scores</span>
              <span className="inline-flex items-center gap-1.5"><CheckCircle2 size={16} className="text-[#1F9C86]" />No invented experience</span>
              <span className="inline-flex items-center gap-1.5"><CheckCircle2 size={16} className="text-[#1F9C86]" />You approve every submission</span>
            </div>
          </div>

          <div className="career-card bg-[#0B1C3A] p-6 text-white sm:p-8">
            <div className="flex items-center justify-between gap-3">
              <p className="career-section-title !text-[#8FA3BE]">Live opportunity brief</p>
              <span className="career-chip career-chip-teal">Real listings</span>
            </div>
            <p className="career-display mt-5 text-[42px] leading-none">
              {loading ? '—' : data?.pagination?.total ?? 0}
            </p>
            <p className="mt-2 text-sm text-[#B9C7DA]">open opportunities in the current catalogue</p>
            <div className="mt-6 space-y-4 border-t border-white/10 pt-6">
              {loading && <Spinner label="Loading live listings…" />}
              {data?.items?.slice(0, 3).map((item) => (
                <Link key={item.id} to={item.url} className="block rounded-xl bg-white/5 p-4 no-underline transition hover:bg-white/10">
                  <p className="text-[11px] uppercase tracking-[0.12em] text-[#3ECFB2]">{item.opportunity_type_label}</p>
                  <p className="mt-1.5 font-semibold leading-snug text-white">{item.title}</p>
                  <p className="mt-1 text-xs text-[#B9C7DA]">{item.organization?.name} · {item.location?.display}</p>
                </Link>
              ))}
              {!loading && !data?.items?.length && (
                <p className="text-sm leading-relaxed text-[#B9C7DA]">
                  The catalogue is being updated. New listings will appear here as soon as they are published.
                </p>
              )}
            </div>
            <Link to="/discover" className="career-btn career-btn-teal mt-6 w-full">Explore all opportunities<ArrowUpRight size={16} /></Link>
            <p className="mt-3 text-center text-[11px] text-[#8FA3BE]">Counts and listings above come from the live API, never sample metrics.</p>
          </div>
        </div>
      </section>

      {/* Opportunity types */}
      <section className="career-shell py-14">
        <p className="career-section-title">One search, sixteen paths</p>
        <div className="mt-5 flex flex-wrap gap-2">
          {TYPE_PREVIEW.map((type) => <span key={type} className="career-chip career-chip-outline !px-4 !py-2">{type}</span>)}
        </div>
      </section>

      {/* Process */}
      <section className="border-y border-[#E3E1DC] bg-white">
        <div className="career-shell py-16 lg:py-20">
          <div className="max-w-2xl">
            <p className="career-section-title">How it works</p>
            <h2 className="career-display mt-3 text-[34px] leading-tight text-[#0B1C3A] sm:text-[42px]">
              From “what fits me?” to an application you can defend.
            </h2>
          </div>
          <div className="mt-10 grid gap-6 md:grid-cols-2 lg:grid-cols-4">
            {PROCESS.map((item) => (
              <div key={item.step} className="border-t-2 border-[#0B1C3A] pt-5">
                <span className="career-display text-sm text-[#F07C2E]">{item.step}</span>
                <h3 className="career-display mt-3 text-xl leading-snug text-[#0B1C3A]">{item.title}</h3>
                <p className="mt-3 text-sm leading-relaxed text-[#5D6B7E]">{item.text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Agent + features */}
      <section className="career-shell py-16 lg:py-20">
        <div className="grid gap-10 lg:grid-cols-[.9fr_1.1fr] lg:items-start">
          <div className="lg:sticky lg:top-24">
            <p className="career-section-title">Your career agent</p>
            <h2 className="career-display mt-3 text-[34px] leading-tight text-[#0B1C3A] sm:text-[42px]">
              Ask a question.<br />Get the evidence with the answer.
            </h2>
            <p className="mt-5 text-[15px] leading-relaxed text-[#5D6B7E]">
              The agent works on your actual profile, matches, documents and application records.
              It proposes actions, but you confirm them. It will not submit an application, invent a qualification,
              or promise you an outcome.
            </p>
            <Link to="/career/agent" className="career-btn career-btn-primary mt-7">Open the agent<ArrowRight size={16} /></Link>
          </div>
          <div className="grid gap-5 sm:grid-cols-2">
            {FEATURES.map((feature) => {
              const Icon = feature.icon;
              return (
                <div key={feature.title} className="career-card p-6">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E3F7F1] text-[#1F9C86]">
                    <Icon size={20} />
                  </div>
                  <h3 className="career-display mt-4 text-xl leading-snug text-[#0B1C3A]">{feature.title}</h3>
                  <p className="mt-3 text-sm leading-relaxed text-[#5D6B7E]">{feature.text}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* Latest opportunities */}
      <section className="border-t border-[#E3E1DC] bg-white">
        <div className="career-shell py-16">
          <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
            <div>
              <p className="career-section-title">Currently open</p>
              <h2 className="career-display mt-3 text-[32px] text-[#0B1C3A]">Start with a real listing.</h2>
            </div>
            <Link to="/discover" className="career-btn career-btn-outline">View all<ArrowUpRight size={15} /></Link>
          </div>
          <div className="grid gap-5 md:grid-cols-3">
            {data?.items?.map((item) => <OpportunityCard key={item.id} item={item} />)}
          </div>
        </div>
      </section>

      {/* CTA */}
      <section className="bg-[#0B1C3A]">
        <div className="career-shell py-16 text-center lg:py-20">
          <h2 className="career-display mx-auto max-w-3xl text-[36px] leading-tight text-white sm:text-[46px]">
            Your experience is enough to start. Make it impossible to misunderstand.
          </h2>
          <p className="mx-auto mt-5 max-w-xl text-[15px] leading-relaxed text-[#B9C7DA]">
            Create your career profile, set your direction and let the agent build your first evidence-backed shortlist.
          </p>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <Link to="/register" className="career-btn career-btn-teal !px-7 !py-3">Create free account<ArrowRight size={16} /></Link>
            <Link to="/discover" className="career-btn !border !border-white/25 !px-7 !py-3 !text-white hover:!bg-white/10">Browse first</Link>
          </div>
        </div>
      </section>
    </div>
  );
}
