import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle, ArrowLeft, ArrowUpRight, CheckCircle2, Download, Eye, Save, Trash2,
} from 'lucide-react';
import { toast } from 'sonner';
import { careerApi, downloadCareerDocument, formatDate } from '../../services/career';
import { ErrorState, Modal, Spinner } from '../../components/career/ui';

export default function DocumentDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [document, setDocument] = useState(null);
  const [text, setText] = useState('');
  const [mode, setMode] = useState('preview');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState('');
  const [confirmArchive, setConfirmArchive] = useState(false);

  const loadDocument = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await careerApi.getDocument(id);
      setDocument(result.document);
      setText(result.document.plain_text || '');
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => { loadDocument(); }, [loadDocument]);

  const save = async () => {
    setBusy('save');
    try {
      const result = await careerApi.updateDocument(id, { plain_text: text });
      setDocument(result.document);
      toast.success('Document saved as a draft. Review and approve it again.');
      setMode('preview');
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy('');
    }
  };

  const approve = async () => {
    setBusy('approve');
    try {
      const result = await careerApi.approveDocument(id);
      setDocument(result.document);
      toast.success('Document approved. It can now be used in an application.');
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy('');
    }
  };

  const download = async () => {
    setBusy('download');
    try {
      const result = await downloadCareerDocument(document);
      if (result.format === 'html') {
        const printWindow = window.open('', '_blank', 'noopener,noreferrer');
        if (printWindow) {
          printWindow.document.write(`<html><head><title>${document.title}</title></head><body>${result.html}</body></html>`);
          printWindow.document.close();
        }
        toast.info(result.message || 'PDF is unavailable here; opened the printable HTML version.');
      } else {
        toast.success('PDF downloaded.');
      }
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy('');
    }
  };

  const archive = async () => {
    setBusy('archive');
    try {
      await careerApi.archiveDocument(id);
      toast.success('Document archived.');
      navigate('/career/documents');
    } catch (err) {
      toast.error(err.message);
      setBusy('');
    }
  };

  if (loading) return <div className="flex justify-center py-24"><Spinner label="Opening document…" /></div>;
  if (error) return <ErrorState error={error} onRetry={loadDocument} />;
  if (!document) return null;

  const approved = document.status === 'approved';

  return (
    <div className="mx-auto max-w-[1100px]">
      <button type="button" className="career-btn career-btn-ghost career-btn-sm mb-5" onClick={() => navigate('/career/documents')}>
        <ArrowLeft size={15} />All documents
      </button>

      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`career-chip ${approved ? 'career-chip-teal' : 'career-chip-orange'}`}>{approved ? 'Approved' : 'Draft'}</span>
            <span className="career-chip career-chip-navy">v{document.version}</span>
            {document.opportunity_title && <span className="career-chip career-chip-outline">Tailored</span>}
          </div>
          <h1 className="career-display mt-3 text-[30px] leading-tight text-[#0B1C3A]">{document.title}</h1>
          <p className="mt-2 text-sm text-[#5D6B7E]">
            Updated {formatDate(document.updated_at)} · Source: {document.ai_provider === 'afritech-structured' ? 'structured profile draft' : document.ai_provider}
          </p>
          {document.generation_notes && <p className="mt-2 text-xs leading-relaxed text-[#5D6B7E]">{document.generation_notes}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={() => setMode(mode === 'preview' ? 'edit' : 'preview')}>
            {mode === 'preview' ? <><Save size={15} />Edit</> : <><Eye size={15} />Preview</>}
          </button>
          <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={download} disabled={busy === 'download'}>
            <Download size={15} />{busy === 'download' ? 'Preparing…' : 'Download'}
          </button>
          {!approved && (
            <button type="button" className="career-btn career-btn-teal career-btn-sm" onClick={approve} disabled={busy === 'approve'}>
              <CheckCircle2 size={15} />Approve
            </button>
          )}
        </div>
      </div>

      {document.warnings?.length > 0 && (
        <div className="mb-5 rounded-xl bg-[#FDECEA] p-4 text-sm text-[#B42318]">
          <p className="flex items-center gap-2 font-semibold"><AlertTriangle size={16} />Check these facts</p>
          <ul className="mt-2 list-disc pl-5">{document.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
        </div>
      )}

      {document.opportunity_kind && (
        <Link to={`/discover/${document.opportunity_kind}/${document.opportunity_ref_id}`} className="mb-5 inline-flex items-center gap-1.5 text-sm font-semibold text-[#1F9C86] no-underline hover:underline">
          View the opportunity this was tailored for<ArrowUpRight size={15} />
        </Link>
      )}

      <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
        <section className="career-card overflow-hidden">
          {mode === 'edit' ? (
            <div className="p-5">
              <label className="career-label" htmlFor="document_text">Document text</label>
              <textarea
                id="document_text"
                className="career-textarea min-h-[560px] font-mono text-[13px] leading-relaxed"
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
              <div className="mt-4 flex items-center justify-between gap-3">
                <p className="career-help">Saving replaces the preview and resets approval, so nothing outdated is sent.</p>
                <button type="button" className="career-btn career-btn-primary" onClick={save} disabled={busy === 'save'}>
                  {busy === 'save' ? 'Saving…' : 'Save changes'}
                </button>
              </div>
            </div>
          ) : (
            <div className="career-doc-preview career-prose bg-white p-7 sm:p-10" dangerouslySetInnerHTML={{ __html: document.content_html || '<p>No preview available.</p>' }} />
          )}
        </section>

        <aside className="space-y-5">
          <section className="career-card p-5">
            <h2 className="career-display text-lg text-[#0B1C3A]">Before you use it</h2>
            <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-relaxed text-[#5D6B7E]">
              <li>Check every role, date, skill and achievement against your real history.</li>
              <li>Approval means you take responsibility for the content.</li>
              <li>Only approved documents can be attached to an internal application.</li>
            </ul>
          </section>
          <section className="career-card p-5">
            <h2 className="career-display text-lg text-[#0B1C3A]">Generation details</h2>
            <p className="mt-3 text-sm text-[#5D6B7E]">Provider: {document.ai_provider}</p>
            <p className="mt-1 text-sm text-[#5D6B7E]">Model/template: {document.ai_model}</p>
            <p className="mt-1 text-sm text-[#5D6B7E]">Template: {document.template}</p>
            {document.approved_at && <p className="mt-1 text-sm text-[#5D6B7E]">Approved {formatDate(document.approved_at)}</p>}
          </section>
          <button type="button" className="career-btn career-btn-danger career-btn-sm w-full" onClick={() => setConfirmArchive(true)}>
            <Trash2 size={14} />Archive document
          </button>
        </aside>
      </div>

      <Modal open={confirmArchive} onClose={() => setConfirmArchive(false)} title="Archive this document?">
        <p className="text-sm leading-relaxed text-[#5D6B7E]">Archived documents are hidden from the library and cannot be attached to new applications.</p>
        <div className="mt-6 flex justify-end gap-3">
          <button type="button" className="career-btn career-btn-outline" onClick={() => setConfirmArchive(false)}>Cancel</button>
          <button type="button" className="career-btn career-btn-danger" onClick={archive} disabled={busy === 'archive'}>Archive</button>
        </div>
      </Modal>
    </div>
  );
}
