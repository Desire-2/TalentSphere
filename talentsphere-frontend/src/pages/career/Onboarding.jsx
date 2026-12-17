import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Check } from 'lucide-react';
import { toast } from 'sonner';
import { careerApi, OPPORTUNITY_TYPE_LABELS } from '../../services/career';
import { ErrorState, Spinner } from '../../components/career/ui';

const WORK_MODES = ['remote', 'hybrid', 'onsite'];
const STEPS = ['Direction', 'Practicalities', 'Your goal'];

function ListInput({ label, value, onChange, placeholder, help }) {
  return (
    <div>
      <label className="career-label" htmlFor={label}>{label}</label>
      <input
        id={label}
        className="career-input"
        value={value.join(', ')}
        placeholder={placeholder}
        onChange={(event) => onChange(event.target.value.split(',').map((item) => item.trim()).filter(Boolean))}
      />
      {help && <p className="career-help">{help}</p>}
    </div>
  );
}

export default function Onboarding() {
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [types, setTypes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [form, setForm] = useState({
    target_roles: [],
    opportunity_types: [],
    preferred_locations: [],
    preferred_countries: [],
    work_modes: [],
    industries: [],
    languages: [],
    min_compensation: '',
    currency: 'RWF',
    availability: '',
    career_goal: '',
    biggest_challenge: '',
  });

  useEffect(() => {
    let active = true;
    Promise.all([careerApi.getTypes(), careerApi.getPreferences()])
      .then(([typeData, preferenceData]) => {
        if (!active) return;
        setTypes(typeData.types);
        const preferences = preferenceData.preferences || {};
        setForm((current) => ({
          ...current,
          ...Object.fromEntries(
            Object.entries(preferences)
              .filter(([key]) => key in current)
              .map(([key, value]) => [
                key,
                Array.isArray(current[key])
                  ? (Array.isArray(value) ? value : [])
                  : (value ?? ''),
              ]),
          ),
          min_compensation: preferences.min_compensation ?? '',
        }));
      })
      .catch(setError)
      .finally(() => active && setLoading(false));
    return () => { active = false; };
  }, []);

  const selectedLabels = useMemo(
    () => form.opportunity_types.map((type) => OPPORTUNITY_TYPE_LABELS[type] || type),
    [form.opportunity_types],
  );

  const toggle = (field, value) => {
    setForm((current) => ({
      ...current,
      [field]: current[field].includes(value)
        ? current[field].filter((item) => item !== value)
        : [...current[field], value],
    }));
  };

  const save = async (complete = false) => {
    setSaving(true);
    setError(null);
    try {
      await careerApi.updatePreferences({
        ...form,
        min_compensation: form.min_compensation === '' ? null : Number(form.min_compensation),
        onboarding_completed: complete || undefined,
      });
      if (complete) {
        toast.success('Your career preferences are saved. Matching is ready.');
        navigate('/career');
      } else {
        toast.success('Progress saved.');
        setStep((current) => Math.min(STEPS.length - 1, current + 1));
      }
    } catch (err) {
      setError(err);
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <div className="flex justify-center py-24"><Spinner label="Loading your preferences…" /></div>;

  return (
    <div className="mx-auto max-w-3xl">
      <button type="button" className="career-btn career-btn-ghost career-btn-sm mb-6" onClick={() => navigate(-1)}>
        <ArrowLeft size={15} />Back
      </button>
      <p className="career-section-title mb-2">Career setup</p>
      <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A]">What should your agent look for?</h1>
      <p className="mt-3 text-[15px] leading-relaxed text-[#5D6B7E]">
        These answers are stored in your profile and can be changed at any time. They affect matching —
        they never exclude you from browsing.
      </p>

      <div className="mb-8 mt-8 flex items-center gap-2">
        {STEPS.map((label, index) => (
          <div key={label} className="flex flex-1 items-center gap-2">
            <span className={`flex h-7 w-7 items-center justify-center rounded-full text-xs font-semibold ${index <= step ? 'bg-[#0B1C3A] text-white' : 'bg-[#E8E6E1] text-[#5D6B7E]'}`}>
              {index < step ? <Check size={14} /> : index + 1}
            </span>
            <span className={`text-sm ${index === step ? 'font-semibold text-[#0B1C3A]' : 'text-[#5D6B7E]'}`}>{label}</span>
            {index < STEPS.length - 1 && <span className="h-px flex-1 bg-[#D8D5CF]" />}
          </div>
        ))}
      </div>

      {error && <div className="mb-6"><ErrorState error={error} /></div>}

      <div className="career-card p-6 sm:p-8">
        {step === 0 && (
          <div className="space-y-7">
            <ListInput
              label="Target roles"
              value={form.target_roles}
              onChange={(value) => setForm({ ...form, target_roles: value })}
              placeholder="Backend engineer, data analyst, product designer"
              help="Separate roles with commas. Used for the role-alignment criterion."
            />
            <div>
              <span className="career-label">Opportunity types</span>
              <p className="career-help mb-3">Choose any of the 16 supported types. Category-specific requirements are shown on each listing.</p>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {types.map((type) => (
                  <button
                    key={type.value}
                    type="button"
                    onClick={() => toggle('opportunity_types', type.value)}
                    className={`rounded-xl border px-3 py-2.5 text-left text-[13px] font-medium transition ${form.opportunity_types.includes(type.value) ? 'border-[#0B1C3A] bg-[#0B1C3A] text-white' : 'border-[#D8D5CF] bg-white text-[#33404F] hover:border-[#0B1C3A]'}`}
                    aria-pressed={form.opportunity_types.includes(type.value)}
                  >
                    {type.label}
                  </button>
                ))}
              </div>
              {selectedLabels.length > 0 && <p className="career-help">Selected: {selectedLabels.join(', ')}</p>}
            </div>
            <ListInput
              label="Industries"
              value={form.industries}
              onChange={(value) => setForm({ ...form, industries: value })}
              placeholder="Fintech, education, health"
            />
          </div>
        )}

        {step === 1 && (
          <div className="space-y-7">
            <ListInput
              label="Preferred locations"
              value={form.preferred_locations}
              onChange={(value) => setForm({ ...form, preferred_locations: value })}
              placeholder="Kigali, Nairobi, Remote"
            />
            <ListInput
              label="Preferred countries"
              value={form.preferred_countries}
              onChange={(value) => setForm({ ...form, preferred_countries: value })}
              placeholder="Rwanda, Kenya, Ghana"
              help="Also used to check nationality eligibility for scholarships."
            />
            <div>
              <span className="career-label">Work modes</span>
              <div className="flex flex-wrap gap-2">
                {WORK_MODES.map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => toggle('work_modes', mode)}
                    className={`career-chip !px-4 !py-2 ${form.work_modes.includes(mode) ? 'career-chip-teal' : 'career-chip-outline'}`}
                    aria-pressed={form.work_modes.includes(mode)}
                  >
                    {mode}
                  </button>
                ))}
              </div>
            </div>
            <div className="grid gap-5 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label className="career-label" htmlFor="min_compensation">Minimum compensation</label>
                <input
                  id="min_compensation"
                  type="number"
                  min="0"
                  className="career-input"
                  value={form.min_compensation}
                  onChange={(event) => setForm({ ...form, min_compensation: event.target.value })}
                  placeholder="400000"
                />
                <p className="career-help">Leave blank if pay is not a deciding factor.</p>
              </div>
              <div>
                <label className="career-label" htmlFor="currency">Currency</label>
                <select id="currency" className="career-select" value={form.currency} onChange={(event) => setForm({ ...form, currency: event.target.value })}>
                  {['RWF', 'KES', 'USD', 'EUR', 'GBP', 'NGN', 'GHS', 'ZAR'].map((currency) => <option key={currency}>{currency}</option>)}
                </select>
              </div>
            </div>
            <div>
              <label className="career-label" htmlFor="availability">Availability</label>
              <select id="availability" className="career-select" value={form.availability} onChange={(event) => setForm({ ...form, availability: event.target.value })}>
                <option value="">Not specified</option>
                <option value="immediate">Immediately</option>
                <option value="2-weeks">Within two weeks</option>
                <option value="1-month">Within a month</option>
                <option value="3-months">In three months</option>
              </select>
            </div>
            <ListInput
              label="Languages"
              value={form.languages}
              onChange={(value) => setForm({ ...form, languages: value })}
              placeholder="English, French, Kinyarwanda"
            />
          </div>
        )}

        {step === 2 && (
          <div className="space-y-7">
            <div>
              <label className="career-label" htmlFor="career_goal">Where do you want your career to go?</label>
              <textarea
                id="career_goal"
                className="career-textarea"
                value={form.career_goal}
                onChange={(event) => setForm({ ...form, career_goal: event.target.value })}
                placeholder="Example: move from support engineering into a backend role working on African fintech infrastructure."
              />
            </div>
            <div>
              <label className="career-label" htmlFor="biggest_challenge">What is the biggest obstacle right now?</label>
              <textarea
                id="biggest_challenge"
                className="career-textarea"
                value={form.biggest_challenge}
                onChange={(event) => setForm({ ...form, biggest_challenge: event.target.value })}
                placeholder="Example: I meet the technical requirements but struggle to show measurable impact in my CV."
              />
              <p className="career-help">The career agent uses this to prioritise practical next steps. It is private to your account.</p>
            </div>
            <div className="rounded-xl bg-[#E3F7F1] p-4 text-sm leading-relaxed text-[#33404F]">
              <strong className="text-[#0B1C3A]">Honest matching promise:</strong> we will tell you when a mandatory
              requirement is not met, explain every score, and never claim that an application guarantees selection.
            </div>
          </div>
        )}

        <div className="mt-8 flex items-center justify-between gap-3 border-t border-[#E3E1DC] pt-6">
          <button type="button" className="career-btn career-btn-ghost" disabled={step === 0 || saving} onClick={() => setStep((current) => current - 1)}>
            <ArrowLeft size={15} />Previous
          </button>
          {step < STEPS.length - 1 ? (
            <button type="button" className="career-btn career-btn-primary" onClick={() => save(false)} disabled={saving}>
              {saving ? 'Saving…' : 'Save and continue'}<ArrowRight size={15} />
            </button>
          ) : (
            <button type="button" className="career-btn career-btn-teal" onClick={() => save(true)} disabled={saving}>
              {saving ? 'Saving…' : 'Finish and see my matches'}<Check size={16} />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
