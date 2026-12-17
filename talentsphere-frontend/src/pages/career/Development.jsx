import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Award, GraduationCap, Lightbulb, Plus, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { careerApi, formatDate } from '../../services/career';
import { EmptyState, ErrorState, Modal, OpportunityCard, Spinner } from '../../components/career/ui';

const EMPTY_EVIDENCE = {
  title: '',
  evidence_type: 'course',
  description: '',
  skills: '',
  url: '',
  issued_at: '',
};

export default function Development() {
  const [gaps, setGaps] = useState(null);
  const [evidence, setEvidence] = useState([]);
  const [learning, setLearning] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [form, setForm] = useState(EMPTY_EVIDENCE);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [gapData, evidenceData, learningData] = await Promise.all([
        careerApi.getSkillGaps(),
        careerApi.getEvidence(),
        careerApi.discover({ types: 'training,apprenticeship,volunteering', per_page: 4 }),
      ]);
      setGaps(gapData);
      setEvidence(evidenceData.items);
      setLearning(learningData.items);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const addEvidence = async (event) => {
    event.preventDefault();
    setSaving(true);
    try {
      await careerApi.addEvidence({
        ...form,
        skills: form.skills.split(',').map((skill) => skill.trim()).filter(Boolean),
      });
      toast.success('Evidence added. It is marked unverified until a provider confirms it.');
      setModalOpen(false);
      setForm(EMPTY_EVIDENCE);
      await load();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <div className="flex justify-center py-24"><Spinner label="Analysing your development path…" /></div>;
  if (error) return <ErrorState error={error} onRetry={load} />;

  return (
    <div className="mx-auto max-w-[1150px]">
      <p className="career-section-title mb-2">Career development</p>
      <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A]">Close the gaps your matches reveal.</h1>
      <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-[#5D6B7E]">
        These are not generic course suggestions. Gaps come from requirements repeated across your strongest matches,
        and learning options are real open opportunities on the platform.
      </p>

      <div className="mt-8 grid gap-6 lg:grid-cols-[1fr_340px]">
        <div className="space-y-6">
          <section className="career-card p-6">
            <div className="flex items-center gap-2">
              <Lightbulb size={20} className="text-[#F07C2E]" />
              <h2 className="career-display text-2xl text-[#0B1C3A]">Repeated skill gaps</h2>
            </div>
            <p className="mt-2 text-sm text-[#5D6B7E]">{gaps?.note}</p>
            {gaps?.workspace?.data?.length ? (
              <div className="mt-5 grid gap-3 sm:grid-cols-2">
                {gaps.workspace.data.map((gap) => (
                  <div key={gap.skill} className="rounded-xl border border-[#E3E1DC] p-4">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="font-semibold capitalize text-[#0B1C3A]">{gap.skill}</h3>
                      <span className="career-chip career-chip-orange">{gap.appears_in} matches</span>
                    </div>
                    <p className="mt-2 text-xs leading-relaxed text-[#5D6B7E]">
                      Add evidence if you already have this skill, or find training and volunteering that builds it.
                    </p>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={() => { setForm({ ...EMPTY_EVIDENCE, title: `${gap.skill} evidence`, skills: gap.skill }); setModalOpen(true); }}>
                        <Plus size={13} />Add evidence
                      </button>
                      <Link to={`/discover?types=training&q=${encodeURIComponent(gap.skill)}`} className="career-btn career-btn-ghost career-btn-sm">Find training</Link>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-4 rounded-xl bg-[#E3F7F1] p-4 text-sm leading-relaxed text-[#33404F]">
                No repeated gaps were found in your current strongest matches. Re-evaluate your matches after updating your profile
                to refresh this analysis.
              </p>
            )}
          </section>

          <section>
            <div className="mb-4 flex items-center justify-between">
              <h2 className="career-display text-2xl text-[#0B1C3A]">Ways to build experience</h2>
              <Link to="/discover?types=training,apprenticeship,volunteering" className="text-sm font-semibold text-[#1F9C86] no-underline hover:underline">See all</Link>
            </div>
            {learning.length ? (
              <div className="grid gap-4 md:grid-cols-2">
                {learning.map((item) => <OpportunityCard key={item.id} item={item} />)}
              </div>
            ) : (
              <EmptyState
                title="No learning opportunities are open right now"
                description="When training, apprenticeships or volunteering roles are published, they will appear here. We do not show invented courses."
                icon={GraduationCap}
              />
            )}
          </section>
        </div>

        <aside>
          <section className="career-card p-5">
            <div className="flex items-center justify-between gap-3">
              <h2 className="career-display text-xl text-[#0B1C3A]">Skill evidence</h2>
              <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={() => setModalOpen(true)}>
                <Plus size={14} />Add
              </button>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-[#5D6B7E]">
              Courses, certificates, projects and assessments you record here become facts the document studio can use.
            </p>
            {evidence.length === 0 ? (
              <p className="mt-4 text-sm text-[#5D6B7E]">No evidence recorded yet.</p>
            ) : (
              <ul className="mt-4 space-y-3">
                {evidence.map((item) => (
                  <li key={item.id} className="rounded-xl border border-[#E3E1DC] p-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold text-[#0B1C3A]">{item.title}</p>
                        <p className="mt-0.5 text-xs capitalize text-[#5D6B7E]">{item.evidence_type} · {item.verified ? 'Verified' : 'Self-recorded'}</p>
                        {item.issued_at && <p className="mt-0.5 text-xs text-[#5D6B7E]">{formatDate(item.issued_at)}</p>}
                      </div>
                      <button type="button" aria-label={`Delete ${item.title}`} className="text-[#B42318]" onClick={async () => {
                        try {
                          await careerApi.deleteEvidence(item.id);
                          setEvidence((current) => current.filter((entry) => entry.id !== item.id));
                          toast.success('Evidence removed.');
                        } catch (err) { toast.error(err.message); }
                      }}>
                        <Trash2 size={15} />
                      </button>
                    </div>
                    {item.skills?.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {item.skills.map((skill) => <span key={skill} className="career-chip !px-2 !py-0.5 text-[11px]">{skill}</span>)}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
          <div className="career-card mt-5 bg-[#0B1C3A] p-5 text-white">
            <Award size={22} className="text-[#3ECFB2]" />
            <h2 className="career-display mt-3 text-xl">Evidence beats adjectives</h2>
            <p className="mt-2 text-sm leading-relaxed text-[#B9C7DA]">
              A project, certificate or measurable outcome strengthens your profile far more than adding another skill buzzword.
            </p>
          </div>
        </aside>
      </div>

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title="Add skill evidence">
        <form onSubmit={addEvidence} className="space-y-4">
          <div>
            <label className="career-label" htmlFor="evidence_title">Title</label>
            <input id="evidence_title" className="career-input" required value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} placeholder="e.g. Data analysis with Python certificate" />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="career-label" htmlFor="evidence_type">Type</label>
              <select id="evidence_type" className="career-select" value={form.evidence_type} onChange={(event) => setForm({ ...form, evidence_type: event.target.value })}>
                {['course', 'certificate', 'project', 'assessment', 'achievement', 'volunteering', 'skill'].map((type) => <option key={type} value={type}>{type}</option>)}
              </select>
            </div>
            <div>
              <label className="career-label" htmlFor="issued_at">Date</label>
              <input id="issued_at" type="date" className="career-input" value={form.issued_at} onChange={(event) => setForm({ ...form, issued_at: event.target.value })} />
            </div>
          </div>
          <div>
            <label className="career-label" htmlFor="evidence_skills">Skills demonstrated</label>
            <input id="evidence_skills" className="career-input" value={form.skills} onChange={(event) => setForm({ ...form, skills: event.target.value })} placeholder="Python, SQL, data visualisation" />
          </div>
          <div>
            <label className="career-label" htmlFor="evidence_url">Link (optional)</label>
            <input id="evidence_url" type="url" className="career-input" value={form.url} onChange={(event) => setForm({ ...form, url: event.target.value })} placeholder="https://…" />
          </div>
          <div>
            <label className="career-label" htmlFor="evidence_description">What did you do?</label>
            <textarea id="evidence_description" className="career-textarea" value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} />
          </div>
          <p className="career-help">Only record evidence that is real. It is stored as self-recorded, not provider-verified.</p>
          <button type="submit" className="career-btn career-btn-primary w-full" disabled={saving}>{saving ? 'Saving…' : 'Save evidence'}</button>
        </form>
      </Modal>
    </div>
  );
}
