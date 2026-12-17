import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowUpRight, BriefcaseBusiness, GraduationCap, Info, Loader2, Pencil,
  Plus, RefreshCw, Save, Trash2, X,
} from 'lucide-react';
import { toast } from 'sonner';
import { careerApi } from '../../services/career';

const HEX_COLOR = /^#[0-9a-fA-F]{6}$/;

const EMPTY_FORM = {
  name: '',
  description: '',
  color: '',
  display_order: '',
  is_active: true,
};

/* One definition per taxonomy so both sections share identical behaviour. */
const SECTIONS = {
  job: {
    key: 'job',
    title: 'Job categories',
    icon: BriefcaseBusiness,
    usageKey: 'job_count',
    usageNoun: 'job',
    empty: 'No job categories yet. Create the first one to give candidates something to filter by.',
    load: async () => {
      const result = await careerApi.getJobCategories();
      return Array.isArray(result) ? result : result?.categories || [];
    },
    create: (body) => careerApi.createJobCategory(body),
    update: (id, body) => careerApi.updateJobCategory(id, body),
    remove: (id) => careerApi.deleteJobCategory(id),
  },
  scholarship: {
    key: 'scholarship',
    title: 'Scholarship categories',
    icon: GraduationCap,
    usageKey: 'scholarship_count',
    usageNoun: 'scholarship',
    empty: 'No scholarship categories yet. Create the first one to group funding opportunities.',
    // The scholarship endpoint answers with a bare JSON array.
    load: async () => {
      const result = await careerApi.getScholarshipCategories();
      return Array.isArray(result) ? result : [];
    },
    create: (body) => careerApi.createScholarshipCategory(body),
    update: (id, body) => careerApi.updateScholarshipCategory(id, body),
    remove: (id) => careerApi.deleteScholarshipCategory(id),
  },
};

function apiError(err, fallback) {
  const errors = err?.data?.errors;
  if (errors && typeof errors === 'object') {
    const first = Object.values(errors)[0];
    if (first) return String(first);
  }
  return err?.message || fallback;
}

function validate(form) {
  if (!form.name.trim()) return 'Category name is required.';
  const color = form.color.trim();
  if (color && !HEX_COLOR.test(color)) return 'Colour must be a hex code like #0B1C3A.';
  const order = form.display_order === '' ? null : Number(form.display_order);
  if (order !== null && !Number.isFinite(order)) return 'Display order must be a number.';
  return null;
}

/* Omit blank/unchanged-by-default keys so the server keeps existing values. */
function buildPayload(form) {
  const payload = {
    name: form.name.trim(),
    description: form.description.trim(),
    is_active: Boolean(form.is_active),
  };
  const color = form.color.trim();
  if (color) payload.color = color;
  const order = form.display_order === '' ? null : Number(form.display_order);
  if (order !== null && Number.isFinite(order)) payload.display_order = Math.trunc(order);
  return payload;
}

function CategorySection({ section }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState(EMPTY_FORM);
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [busy, setBusy] = useState(null); // 'save' | `delete-<id>`

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await section.load();
      setItems(Array.isArray(data) ? data : []);
    } catch (err) {
      toast.error(apiError(err, `Could not load ${section.title.toLowerCase()}.`));
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [section]);

  useEffect(() => { load(); }, [load]);

  const updateField = (key, value) => setForm((prev) => ({ ...prev, [key]: value }));

  const startCreate = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setShowForm(true);
  };

  const startEdit = (item) => {
    setEditingId(item.id);
    setForm({
      name: item.name || '',
      description: item.description || '',
      color: item.color || '',
      display_order: item.display_order === null || item.display_order === undefined
        ? ''
        : String(item.display_order),
      is_active: item.is_active !== false,
    });
    setShowForm(true);
  };

  const closeForm = () => {
    setShowForm(false);
    setEditingId(null);
    setForm(EMPTY_FORM);
  };

  const submit = async (event) => {
    event.preventDefault();
    const problem = validate(form);
    if (problem) {
      toast.error(problem);
      return;
    }
    setBusy('save');
    try {
      const payload = buildPayload(form);
      if (editingId) {
        await section.update(editingId, payload);
        toast.success('Category updated.');
      } else {
        await section.create(payload);
        toast.success('Category created.');
      }
      closeForm();
      await load(); // Always reload from the server — no optimistic state.
    } catch (err) {
      toast.error(apiError(err, 'Could not save the category.'));
    } finally {
      setBusy(null);
    }
  };

  const remove = async (item) => {
    const confirmed = window.confirm(
      `Delete "${item.name}"? If records still reference it, the server hides it instead of deleting it.`,
    );
    if (!confirmed) return;
    const key = `delete-${item.id}`;
    setBusy(key);
    try {
      const result = await section.remove(item.id);
      if (result?.deactivated) {
        // Not an error: the category is still referenced, so the server hid it.
        toast.info(result.message || `"${item.name}" is still in use, so it was hidden instead of deleted.`);
      } else {
        toast.success('Category deleted.');
      }
      await load();
    } catch (err) {
      toast.error(apiError(err, 'Could not delete this category.'));
    } finally {
      setBusy(null);
    }
  };

  const Icon = section.icon;
  const headingId = `${section.key}-categories-heading`;

  return (
    <section className="mb-10" aria-labelledby={headingId}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#0B1C3A] text-[#3ECFB2]">
            <Icon size={18} />
          </span>
          <div>
            <h2 id={headingId} className="career-display text-lg font-semibold text-[#0B1C3A]">{section.title}</h2>
            <p className="text-xs text-[#5D6370]">
              {loading ? 'Loading…' : `${items.length} ${items.length === 1 ? 'category' : 'categories'}`}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={load} disabled={loading}>
            {loading ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />}Refresh
          </button>
          <button type="button" className="career-btn career-btn-teal career-btn-sm" onClick={startCreate}>
            <Plus size={15} />New category
          </button>
        </div>
      </div>

      {showForm && (
        <form onSubmit={submit} className="career-card mb-4 border-l-4 !border-l-[#3ECFB2] p-5">
          <div className="mb-4 flex items-center justify-between gap-3">
            <p className="career-section-title">{editingId ? 'Edit category' : 'New category'}</p>
            <button
              type="button"
              className="career-btn career-btn-ghost career-btn-sm"
              onClick={closeForm}
              aria-label="Close form"
            >
              <X size={15} />
            </button>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <div>
              <label className="career-label" htmlFor={`${section.key}-name`}>Name *</label>
              <input
                id={`${section.key}-name`}
                className="career-input"
                value={form.name}
                onChange={(event) => updateField('name', event.target.value)}
                placeholder="e.g. Software & data"
              />
            </div>
            <div>
              <label className="career-label" htmlFor={`${section.key}-color`}>Colour</label>
              <div className="flex items-center gap-2">
                <input
                  type="color"
                  aria-label="Colour swatch"
                  className="h-[42px] w-12 shrink-0 cursor-pointer rounded-xl border border-[#D8D5CF] bg-white p-1"
                  value={HEX_COLOR.test(form.color) ? form.color : '#3ECFB2'}
                  onChange={(event) => updateField('color', event.target.value)}
                />
                <input
                  id={`${section.key}-color`}
                  className="career-input"
                  value={form.color}
                  onChange={(event) => updateField('color', event.target.value)}
                  placeholder="#3ECFB2"
                />
              </div>
            </div>
            <div>
              <label className="career-label" htmlFor={`${section.key}-order`}>Display order</label>
              <input
                id={`${section.key}-order`}
                type="number"
                className="career-input"
                value={form.display_order}
                onChange={(event) => updateField('display_order', event.target.value)}
                placeholder="0"
              />
            </div>
            <div className="flex items-end pb-1">
              <label className="flex items-center gap-2 text-sm text-[#5D6370]" htmlFor={`${section.key}-active`}>
                <input
                  id={`${section.key}-active`}
                  type="checkbox"
                  className="h-4 w-4 accent-[#0B1C3A]"
                  checked={form.is_active}
                  onChange={(event) => updateField('is_active', event.target.checked)}
                />
                Active — visible to candidates
              </label>
            </div>
            <div className="sm:col-span-2 xl:col-span-2">
              <label className="career-label" htmlFor={`${section.key}-description`}>Description</label>
              <input
                id={`${section.key}-description`}
                className="career-input"
                value={form.description}
                onChange={(event) => updateField('description', event.target.value)}
                placeholder="Short line shown next to the category"
              />
            </div>
          </div>
          <div className="mt-4 flex flex-wrap items-center justify-end gap-2">
            <p className="career-help mr-auto max-w-md">
              {editingId
                ? 'Saving with Active off hides the category from candidates; it drops out of this list after reload.'
                : 'Slug and audit history are handled by the server.'}
            </p>
            <button type="button" className="career-btn career-btn-ghost career-btn-sm" onClick={closeForm}>
              Cancel
            </button>
            <button type="submit" className="career-btn career-btn-primary career-btn-sm" disabled={busy === 'save'}>
              {busy === 'save' ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />}
              {editingId ? 'Save changes' : 'Create category'}
            </button>
          </div>
        </form>
      )}

      {loading && (
        <div className="career-card flex items-center justify-center p-10">
          <Loader2 size={22} className="animate-spin text-[#146B5C]" />
        </div>
      )}

      {!loading && items.length === 0 && (
        <div className="career-card p-10 text-center text-sm text-[#5D6370]">
          <p>{section.empty}</p>
          <button type="button" className="career-btn career-btn-teal career-btn-sm mt-4" onClick={startCreate}>
            <Plus size={15} />New category
          </button>
        </div>
      )}

      {!loading && items.length > 0 && (
        <div className="space-y-3">
          {items.map((item) => {
            const count = Number(item[section.usageKey]) || 0;
            const deleteKey = `delete-${item.id}`;
            return (
              <article
                key={item.id}
                className="career-card flex flex-col gap-4 p-5 lg:flex-row lg:items-center lg:justify-between"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="career-display text-base font-semibold text-[#0B1C3A]">{item.name}</h3>
                    <span className="career-chip career-chip-outline">{item.slug}</span>
                    <span className={`career-chip ${item.is_active !== false ? 'career-chip-teal' : 'career-chip-orange'}`}>
                      {item.is_active !== false ? 'Active' : 'Hidden'}
                    </span>
                    <span className="career-chip career-chip-navy">
                      {count} {count === 1 ? section.usageNoun : `${section.usageNoun}s`}
                    </span>
                    {item.color ? (
                      <span
                        className="h-3.5 w-3.5 rounded-full border border-[#D8D5CF]"
                        style={{ backgroundColor: item.color }}
                        aria-hidden="true"
                      />
                    ) : null}
                  </div>
                  <p className="mt-1.5 text-sm text-[#5D6370]">{item.description || 'No description.'}</p>
                  <p className="mt-1 text-xs text-[#5D6370]">Display order {item.display_order ?? 0}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    className="career-btn career-btn-sm career-btn-outline"
                    onClick={() => startEdit(item)}
                    disabled={Boolean(busy)}
                  >
                    <Pencil size={15} />Edit
                  </button>
                  <button
                    type="button"
                    className="career-btn career-btn-sm career-btn-danger"
                    onClick={() => remove(item)}
                    disabled={busy === deleteKey}
                  >
                    {busy === deleteKey ? <Loader2 size={15} className="animate-spin" /> : <Trash2 size={15} />}Delete
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

export default function AdminCategories() {
  return (
    <div className="mx-auto max-w-[1200px] px-4 py-8 sm:px-6 lg:px-8">
      <header className="mb-7 flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="career-section-title mb-2">Administration</p>
          <h1 className="career-display text-[32px] leading-tight text-[#0B1C3A]">Categories</h1>
          <p className="mt-3 max-w-2xl text-sm leading-relaxed text-[#5D6370]">
            Manage the taxonomies candidates use to filter jobs and scholarships. Create, rename, recolour and hide
            entries — every change is audited on the server.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link to="/admin/opportunities" className="career-btn career-btn-outline career-btn-sm">
            Opportunity review <ArrowUpRight size={15} />
          </Link>
          <Link to="/discover" className="career-btn career-btn-primary career-btn-sm">
            Public directory <ArrowUpRight size={15} />
          </Link>
        </div>
      </header>

      <div className="career-card mb-8 flex items-start gap-3 p-4">
        <Info size={18} className="mt-0.5 shrink-0 text-[#F07C2E]" />
        <p className="text-sm leading-relaxed text-[#5D6370]">
          <span className="font-semibold text-[#0B1C3A]">Opportunity types</span> (full-time job, hackathon, tender …)
          are defined in code so validation, AI prompts and discovery never drift apart — they are not editable here.
          The categories below only group listings <em>within</em> each type.
        </p>
      </div>

      <CategorySection section={SECTIONS.job} />
      <CategorySection section={SECTIONS.scholarship} />
    </div>
  );
}
