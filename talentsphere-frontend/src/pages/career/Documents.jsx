import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Archive, Download, FilePlus2, FileText, Mail, RotateCcw, ScanSearch, Sparkles, Trash2, Upload, Wand2,
} from 'lucide-react';
import { toast } from 'sonner';
import { careerApi, formatDate } from '../../services/career';
import { resumeIntelligenceService } from '../../services/resumeIntelligenceService';
import { EmptyState, ErrorState, Modal, Spinner } from '../../components/career/ui';

const FILTERS = [
  ['', 'All documents'],
  ['cv', 'CVs'],
  ['cover_letter', 'Cover letters'],
  ['personal_statement', 'Statements'],
  ['trash', 'Deleted'],
];

const RIE_TYPE_LABELS = { RESUME: 'CV', COVER_LETTER: 'Cover letter' };

function rieHref(doc) {
  const base = doc.document_type === 'COVER_LETTER' ? '/career/resume-intelligence/cover-letter' : '/career/resume-intelligence/cv';
  return `${base}/${doc.id}`;
}

export default function Documents() {
  const navigate = useNavigate();
  const [studioDocs, setStudioDocs] = useState([]);
  const [rieDocs, setRieDocs] = useState([]);
  const [rieWorkspace, setRieWorkspace] = useState(null);
  const [filter, setFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState('');
  const [confirmArchive, setConfirmArchive] = useState(null);
  const [confirmDelete, setConfirmDelete] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [legacy, rie, workspace] = await Promise.allSettled([
        careerApi.getDocuments({}),
        resumeIntelligenceService.listDocuments({ include_deleted: true }),
        resumeIntelligenceService.getWorkspace(),
      ]);
      if (legacy.status === 'fulfilled') setStudioDocs(legacy.value.items || []);
      if (rie.status === 'fulfilled') setRieDocs(rie.value.documents || []);
      if (workspace.status === 'fulfilled') setRieWorkspace(workspace.value.workspace || workspace.value || null);
      if (legacy.status === 'rejected' && rie.status === 'rejected') throw legacy.reason;
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const createMasterCv = async () => {
    setCreating(true);
    try {
      const result = await careerApi.generateDocument({ document_type: 'cv' });
      toast.success('Master CV draft created from your profile facts.');
      navigate(`/career/documents/${result.document.id}`);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setCreating(false);
    }
  };

  const exportRie = async (doc, format) => {
    setBusy(`export-${doc.id}-${format}`);
    try {
      await resumeIntelligenceService.exportDocument(doc.id, format, 'download');
      toast.success(`${format.toUpperCase()} downloaded.`);
    } catch (err) {
      toast.error(err.message || 'Export failed.');
    } finally {
      setBusy('');
    }
  };

  const deleteRie = async (doc) => {
    setBusy(`delete-${doc.id}`);
    try {
      await resumeIntelligenceService.deleteDocument(doc.id);
      toast.success('Document moved to Deleted. You can restore it any time.');
      setConfirmDelete(null);
      await load();
    } catch (err) {
      toast.error(err.message || 'Could not delete the document.');
    } finally {
      setBusy('');
    }
  };

  const restoreRie = async (doc) => {
    setBusy(`restore-${doc.id}`);
    try {
      await resumeIntelligenceService.restoreDocument(doc.id);
      toast.success('Document restored.');
      await load();
    } catch (err) {
      toast.error(err.message || 'Could not restore the document.');
    } finally {
      setBusy('');
    }
  };

  const archiveStudio = async (doc) => {
    setBusy(`archive-${doc.id}`);
    try {
      await careerApi.archiveDocument(doc.id);
      toast.success('Document archived.');
      setConfirmArchive(null);
      await load();
    } catch (err) {
      toast.error(err.message);
      setConfirmArchive(null);
    } finally {
      setBusy('');
    }
  };

  const items = useMemo(() => {
    const studio = studioDocs
      .filter((doc) => doc.status !== 'archived')
      .map((doc) => ({
        key: `studio-${doc.id}`,
        source: 'studio',
        id: doc.id,
        title: doc.title,
        type: doc.document_type,
        typeLabel: (doc.document_type || '').replace('_', ' '),
        status: doc.status,
        href: `/career/documents/${doc.id}`,
        updatedAt: doc.updated_at,
        versionLabel: `Version ${doc.version}`,
        note: doc.generation_notes,
        isPrimary: doc.is_primary,
        raw: doc,
      }));
    const rie = rieDocs.map((doc) => ({
      key: `rie-${doc.id}`,
      source: 'rie',
      id: doc.id,
      title: doc.title || 'Untitled',
      type: doc.document_type === 'COVER_LETTER' ? 'cover_letter' : 'cv',
      typeLabel: RIE_TYPE_LABELS[doc.document_type] || doc.document_type,
      status: doc.deleted_at ? 'deleted' : (doc.status || 'ACTIVE').toLowerCase(),
      href: rieHref(doc),
      updatedAt: doc.updated_at,
      versionLabel: `v${doc.current_version_number ?? 1}`,
      company: doc.company_name,
      role: doc.role_title,
      templateKey: doc.template_key,
      deleted: Boolean(doc.deleted_at),
      raw: doc,
    }));
    return [...rie, ...studio];
  }, [studioDocs, rieDocs]);

  const visible = useMemo(() => {
    if (filter === 'trash') return items.filter((item) => item.deleted);
    const list = items.filter((item) => !item.deleted);
    if (!filter) return list;
    if (filter === 'personal_statement') return list.filter((item) => item.source === 'studio' && item.type === 'personal_statement');
    return list.filter((item) => item.type === filter);
  }, [items, filter]);

  const counts = rieWorkspace?.counts || {};
  const hasAny = items.length > 0;

  return (
    <div className="mx-auto max-w-[1100px]">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="career-section-title mb-2">Document studio</p>
          <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A]">CVs and letters you can stand behind.</h1>
          <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-[#5D6B7E]">
            Everything in one library: Career Agent drafts, uploaded CVs, optimized copies, tailored versions and
            grounded cover letters. Edit, compare versions, change the design, download or delete — originals are preserved.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to="/career/resume-intelligence/cv/new" className="career-btn career-btn-outline">
            <FilePlus2 size={16} />New CV
          </Link>
          <Link to="/career/resume-intelligence" className="career-btn career-btn-outline">
            <Upload size={16} />Upload CV
          </Link>
          <button type="button" className="career-btn career-btn-primary" onClick={createMasterCv} disabled={creating}>
            <Sparkles size={16} />{creating ? 'Creating…' : 'New master CV'}
          </button>
        </div>
      </div>

      <div className="mb-5 mt-7 flex flex-wrap gap-2">
        {FILTERS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            className={`career-chip !px-4 !py-2 ${filter === value ? 'career-chip-navy' : 'career-chip-outline'}`}
            onClick={() => setFilter(value)}
          >
            {label}
          </button>
        ))}
      </div>

      {loading && <div className="flex justify-center py-20"><Spinner label="Loading your documents…" /></div>}
      {error && <ErrorState error={error} onRetry={load} />}
      {!loading && !error && visible.length === 0 && (
        hasAny ? (
          <EmptyState
            title="Nothing in this view"
            description="Try a different filter, or open the full library."
            action={<button type="button" className="career-btn career-btn-outline" onClick={() => setFilter('')}>Show all documents</button>}
            icon={FileText}
          />
        ) : (
          <EmptyState
            title="No documents yet"
            description="Upload a CV, build one from scratch, or create a master CV from your profile facts. Tailored CVs and cover letters appear here as you create them."
            action={
              <div className="flex flex-wrap gap-2">
                <Link to="/career/resume-intelligence" className="career-btn career-btn-primary"><Upload size={16} />Upload or build a CV</Link>
                <button type="button" className="career-btn career-btn-outline" onClick={createMasterCv} disabled={creating}>
                  <Sparkles size={16} />{creating ? 'Creating…' : 'New master CV'}
                </button>
              </div>
            }
            icon={FileText}
          />
        )
      )}

      <div className="grid gap-4 md:grid-cols-2">
        {visible.map((item) => (
          <div key={item.key} className="career-card career-card-hover flex flex-col p-5">
            <Link to={item.href} className="no-underline">
              <div className="flex items-start justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`career-chip ${item.status === 'approved' ? 'career-chip-teal' : item.deleted ? 'career-chip-orange' : 'career-chip-orange'}`}>
                    {item.deleted ? 'Deleted' : item.status === 'approved' ? 'Approved' : item.status === 'draft' ? 'Draft' : item.status.replace('_', ' ')}
                  </span>
                  {item.source === 'rie' && <span className="career-chip career-chip-navy">Resume Intelligence</span>}
                  {item.source === 'studio' && <span className="career-chip career-chip-outline">Career Agent</span>}
                  {item.isPrimary && <span className="career-chip career-chip-navy">Master</span>}
                </div>
                {item.source === 'rie' && item.type === 'cover_letter'
                  ? <Mail size={20} className="text-[#5D6B7E]" />
                  : <FileText size={20} className="text-[#5D6B7E]" />}
              </div>
              <h2 className="career-display mt-3 text-lg leading-snug text-[#0B1C3A]">{item.title}</h2>
              <p className="mt-2 text-sm capitalize text-[#5D6B7E]">
                {item.typeLabel} · {item.versionLabel}
                {item.templateKey ? ` · ${String(item.templateKey).replace(/_/g, ' ')}` : ''}
              </p>
              {(item.company || item.role) && (
                <p className="mt-1 text-sm text-[#5D6B7E]">
                  {[item.role, item.company].filter(Boolean).join(' at ')}
                </p>
              )}
              <p className="mt-1 text-xs text-[#5D6B7E]">Updated {formatDate(item.updatedAt)}</p>
              {item.note && <p className="mt-3 line-clamp-2 text-xs leading-relaxed text-[#5D6B7E]">{item.note}</p>}
            </Link>

            <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-[#E8E5DF] pt-3">
              {item.deleted ? (
                <button
                  type="button"
                  className="career-btn career-btn-outline career-btn-sm"
                  onClick={() => restoreRie(item.raw)}
                  disabled={busy === `restore-${item.id}`}
                >
                  <RotateCcw size={14} />{busy === `restore-${item.id}` ? 'Restoring…' : 'Restore'}
                </button>
              ) : (
                <>
                  {item.source === 'rie' && (
                    <>
                      <button
                        type="button"
                        className="career-btn career-btn-outline career-btn-sm"
                        onClick={() => exportRie(item.raw, 'pdf')}
                        disabled={busy === `export-${item.id}-pdf`}
                      >
                        <Download size={14} />{busy === `export-${item.id}-pdf` ? 'Preparing…' : 'PDF'}
                      </button>
                      <button
                        type="button"
                        className="career-btn career-btn-outline career-btn-sm"
                        onClick={() => exportRie(item.raw, 'docx')}
                        disabled={busy === `export-${item.id}-docx`}
                      >
                        <Download size={14} />{busy === `export-${item.id}-docx` ? 'Preparing…' : 'DOCX'}
                      </button>
                    </>
                  )}
                  {item.source === 'studio' && (
                    <button
                      type="button"
                      className="career-btn career-btn-outline career-btn-sm"
                      onClick={() => setConfirmArchive(item)}
                    >
                      <Archive size={14} />Archive
                    </button>
                  )}
                  {item.source === 'rie' && (
                    <button
                      type="button"
                      className="career-btn career-btn-ghost career-btn-sm ml-auto text-[#B42318]"
                      onClick={() => setConfirmDelete(item)}
                    >
                      <Trash2 size={14} />Delete
                    </button>
                  )}
                </>
              )}
              <Link to={item.href} className="career-btn career-btn-ghost career-btn-sm ml-auto no-underline">Open<ScanSearch size={14} /></Link>
            </div>
          </div>
        ))}
      </div>

      {!loading && !error && (
        <section className="career-card mt-8 p-6">
          <h2 className="career-display text-xl text-[#0B1C3A]">Analyses and reports</h2>
          <p className="mt-2 text-sm leading-relaxed text-[#5D6B7E]">
            Match reports, optimization sessions and job descriptions live in the Resume Intelligence workspace.
          </p>
          <div className="mt-4 grid gap-3 sm:grid-cols-3">
            <Link to="/career/resume-intelligence" className="career-card career-card-hover flex items-center gap-3 p-4 no-underline">
              <ScanSearch size={20} className="text-[#1F9C86]" />
              <div>
                <p className="text-sm font-semibold text-[#0B1C3A]">{counts.match_reports ?? 0} match reports</p>
                <p className="text-xs text-[#5D6B7E]">Explainable ATS-style scores</p>
              </div>
            </Link>
            <Link to="/career/resume-intelligence" className="career-card career-card-hover flex items-center gap-3 p-4 no-underline">
              <Wand2 size={20} className="text-[#1F9C86]" />
              <div>
                <p className="text-sm font-semibold text-[#0B1C3A]">{counts.optimization_sessions ?? 0} optimizations</p>
                <p className="text-xs text-[#5D6B7E]">Reviewable suggestion sessions</p>
              </div>
            </Link>
            <Link to="/career/resume-intelligence" className="career-card career-card-hover flex items-center gap-3 p-4 no-underline">
              <Mail size={20} className="text-[#1F9C86]" />
              <div>
                <p className="text-sm font-semibold text-[#0B1C3A]">{counts.cover_letters ?? 0} cover letters</p>
                <p className="text-xs text-[#5D6B7E]">Grounded, editable drafts</p>
              </div>
            </Link>
          </div>
        </section>
      )}

      <Modal open={Boolean(confirmArchive)} onClose={() => setConfirmArchive(null)} title="Archive this document?">
        <p className="text-sm leading-relaxed text-[#5D6B7E]">Archived documents are hidden from the library and cannot be attached to new applications.</p>
        <div className="mt-6 flex justify-end gap-3">
          <button type="button" className="career-btn career-btn-outline" onClick={() => setConfirmArchive(null)}>Cancel</button>
          <button type="button" className="career-btn career-btn-danger" onClick={() => archiveStudio(confirmArchive.raw)} disabled={busy === `archive-${confirmArchive?.id}`}>Archive</button>
        </div>
      </Modal>

      <Modal open={Boolean(confirmDelete)} onClose={() => setConfirmDelete(null)} title="Delete this document?">
        <p className="text-sm leading-relaxed text-[#5D6B7E]">
          {confirmDelete?.title} moves to Deleted. Versions and history are preserved, and you can restore it from the Deleted filter.
        </p>
        <div className="mt-6 flex justify-end gap-3">
          <button type="button" className="career-btn career-btn-outline" onClick={() => setConfirmDelete(null)}>Cancel</button>
          <button type="button" className="career-btn career-btn-danger" onClick={() => deleteRie(confirmDelete.raw)} disabled={busy === `delete-${confirmDelete?.id}`}>Delete</button>
        </div>
      </Modal>
    </div>
  );
}