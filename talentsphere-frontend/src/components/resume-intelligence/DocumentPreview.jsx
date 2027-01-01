import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ChevronLeft, ChevronRight, Download, FileText, Maximize2, Minimize2, RotateCcw, Save, X, ZoomIn, ZoomOut,
} from 'lucide-react';
import { toast } from 'sonner';
import { resumeIntelligenceService } from '../../services/resumeIntelligenceService';
import './DocumentPreview.css';

const ZOOM_STEPS = [0.5, 0.75, 1, 1.25, 1.5, 2];
const DEFAULT_ZOOM = 1;

export function DocumentPreview({
  document,
  documentType,
  onClose,
  onApprove,
  onReject,
  onEdit,
  onRegenerate,
  onExport,
  changes = [],
  readOnly = false,
  showChanges = true,
}) {
  const [zoomIndex, setZoomIndex] = useState(ZOOM_STEPS.indexOf(DEFAULT_ZOOM));
  const [currentPage, setCurrentPage] = useState(1);
  const [pageCount, setPageCount] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [showChangePanel, setShowChangePanel] = useState(showChanges && changes.length > 0);
  const [selectedChange, setSelectedChange] = useState(null);
  const pdfRef = useRef(null);
  const containerRef = useRef(null);

  const zoom = ZOOM_STEPS[zoomIndex];

  const documentId = document?.id || document?.document_id;
  const content = document?.structured_content || document?.content || {};

  useEffect(() => {
    if (documentId) {
      loadPageCount();
    }
  }, [documentId, documentType]);

  const loadPageCount = async () => {
    try {
      const res = await resumeIntelligenceService.getDocumentPageCount(documentId, documentType);
      setPageCount(res?.page_count || res?.pages || 1);
    } catch (e) {
      setPageCount(1);
    }
  };

  const handleZoomIn = () => setZoomIndex(i => Math.min(i + 1, ZOOM_STEPS.length - 1));
  const handleZoomOut = () => setZoomIndex(i => Math.max(i - 1, 0));
  const handleZoomReset = () => setZoomIndex(ZOOM_STEPS.indexOf(DEFAULT_ZOOM));

  const handlePrevPage = () => setCurrentPage(p => Math.max(1, p - 1));
  const handleNextPage = () => setCurrentPage(p => Math.min(pageCount, p + 1));

  const handleExport = async (format) => {
    setLoading(true);
    try {
      await resumeIntelligenceService.exportDocument(documentId, format);
      toast.success(`${format.toUpperCase()} downloaded`);
    } catch (e) {
      toast.error(e.message || 'Export failed');
    } finally {
      setLoading(false);
    }
  };

  const handleApprove = () => {
    if (onApprove) onApprove(documentId);
  };

  const handleReject = () => {
    if (onReject) onReject(documentId);
  };

  const handleEdit = () => {
    if (onEdit) onEdit(documentId);
  };

  const handleRegenerate = () => {
    if (onRegenerate) onRegenerate(documentId);
  };

  const renderChangeBadge = (change) => {
    const colors = {
      CONTENT_ADDED: 'bg-green-100 text-green-800',
      CONTENT_MODIFIED: 'bg-blue-100 text-blue-800',
      CONTENT_REMOVED: 'bg-red-100 text-red-800',
      REORDERED: 'bg-purple-100 text-purple-800',
      REPHRASED: 'bg-orange-100 text-orange-800',
      METRIC_ADDED: 'bg-teal-100 text-teal-800',
      KEYWORD_ADDED: 'bg-indigo-100 text-indigo-800',
    };
    const labels = {
      CONTENT_ADDED: 'Added',
      CONTENT_MODIFIED: 'Modified',
      CONTENT_REMOVED: 'Removed',
      REORDERED: 'Reordered',
      REPHRASED: 'Rephrased',
      METRIC_ADDED: 'Metric Added',
      KEYWORD_ADDED: 'Keyword Added',
    };
    return (
      <span className={`ri-change-badge ${colors[change.change_type] || 'bg-gray-100 text-gray-800'}`}>
        {labels[change.change_type] || change.change_type}
      </span>
    );
  };

  if (!document) {
    return (
      <div className="ri-preview-empty">
        <FileText size={48} color="#9FB2CC" />
        <p>No document to preview</p>
      </div>
    );
  }

  return (
    <div className="ri-preview-container" ref={containerRef}>
      <div className="ri-preview-header">
        <div className="ri-preview-title">
          <h2>{documentType === 'COVER_LETTER' ? 'Cover Letter' : 'CV'}</h2>
          <span className="ri-doc-name">{document.title || document.name || 'Untitled'}</span>
        </div>
        <div className="ri-preview-actions">
          {showChanges && changes.length > 0 && (
            <button
              type="button"
              className={`ri-btn ri-btn-outline ri-btn-sm ${showChangePanel ? 'ri-btn-primary' : ''}`}
              onClick={() => setShowChangePanel(!showChangePanel)}
            >
              {showChangePanel ? 'Hide Changes' : `Show Changes ({changes.length})`}
            </button>
          )}
          <div className="ri-zoom-controls">
            <button type="button" className="ri-btn ri-btn-ghost ri-btn-sm" onClick={handleZoomOut} disabled={zoomIndex === 0} title="Zoom out">
              <ZoomOut size={14} />
            </button>
            <span className="ri-zoom-level">{Math.round(zoom * 100)}%</span>
            <button type="button" className="ri-btn ri-btn-ghost ri-btn-sm" onClick={handleZoomIn} disabled={zoomIndex === ZOOM_STEPS.length - 1} title="Zoom in">
              <ZoomIn size={14} />
            </button>
            <button type="button" className="ri-btn ri-btn-ghost ri-btn-sm" onClick={handleZoomReset} title="Reset zoom">
              <RotateCcw size={14} />
            </button>
          </div>
          <div className="ri-page-controls">
            <button type="button" className="ri-btn ri-btn-ghost ri-btn-sm" onClick={handlePrevPage} disabled={currentPage === 1}>
              <ChevronLeft size={14} />
            </button>
            <span className="ri-page-indicator">Page {currentPage} of {pageCount}</span>
            <button type="button" className="ri-btn ri-btn-ghost ri-btn-sm" onClick={handleNextPage} disabled={currentPage >= pageCount}>
              <ChevronRight size={14} />
            </button>
          </div>
          {!readOnly && (
            <>
              <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={handleExport} disabled={loading}>
                <Download size={14} /> PDF
              </button>
              <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={handleExport} disabled={loading}>
                <FileText size={14} /> DOCX
              </button>
              {onEdit && <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={handleEdit}><Maximize2 size={14} /> Edit</button>}
              {onRegenerate && <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={handleRegenerate}><RotateCcw size={14} /> Regenerate</button>}
            </>
          )}
          {onApprove && !readOnly && (
            <>
              <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={handleReject}>
                <X size={14} /> Reject
              </button>
              <button type="button" className="ri-btn ri-btn-primary ri-btn-sm" onClick={handleApprove} disabled={loading}>
                <Save size={14} /> Approve & Save
              </button>
            </>
          )}
        </div>
      </div>

      <div className="ri-preview-body">
        {showChangePanel && changes.length > 0 && (
          <aside className="ri-change-panel">
            <div className="ri-change-panel-header">
              <h3>Proposed Changes</h3>
              <button type="button" className="ri-btn ri-btn-ghost ri-btn-sm" onClick={() => setShowChangePanel(false)}>
                <X size={14} />
              </button>
            </div>
            <div className="ri-change-list">
              {changes.map((change) => (
                <div key={change.change_id} className={`ri-change-item ${selectedChange?.change_id === change.change_id ? 'selected' : ''}`} onClick={() => setSelectedChange(change)}>
                  {renderChangeBadge(change)}
                  <div className="ri-change-details">
                    <div className="ri-change-section">{change.section.replace(/_/g, ' ')}</div>
                    <div className="ri-change-desc">{change.rationale}</div>
                  </div>
                  <div className="ri-change-actions">
                    {change.accepted === null && (
                      <>
                        <button type="button" className="ri-btn ri-btn-teal ri-btn-xs" onClick={(e) => { e.stopPropagation(); /* accept */ }}>
                          Accept
                        </button>
                        <button type="button" className="ri-btn ri-btn-outline ri-btn-xs" onClick={(e) => { e.stopPropagation(); /* reject */ }}>
                          Reject
                        </button>
                      </>
                    )}
                    {change.accepted === true && <span className="ri-change-accepted">Accepted</span>}
                    {change.accepted === false && <span className="ri-change-rejected">Rejected</span>}
                  </div>
                </div>
              ))}
            </div>
            {selectedChange && (
              <div className="ri-change-detail">
                <h4>Change Detail</h4>
                <pre>{JSON.stringify(selectedChange, null, 2)}</pre>
              </div>
            )}
          </aside>
        )}

        <div className={`ri-preview-canvas ${showChangePanel ? 'with-panel' : ''}`}>
          <div
            className="ri-pdf-viewer"
            style={{ transform: `scale(${zoom})`, transformOrigin: 'top center' }}
            ref={pdfRef}
          >
            {documentType === 'COVER_LETTER' ? (
              <CoverLetterPreview content={content} />
            ) : (
              <CVPreview content={content} />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function CVPreview({ content }) {
  const header = content?.header || {};
  const sections = content?.sections || [];

  return (
    <div className="ri-cv-preview">
      <header className="ri-cv-header">
        <h1 className="ri-cv-name">{header.name || ''}</h1>
        <div className="ri-cv-role">{header.professional_title || ''}</div>
        <div className="ri-cv-contact">
          {header.email && <span>{header.email}</span>}
          {header.phone && <span>{header.phone}</span>}
          {header.location && <span>{header.location}</span>}
          {header.links?.map((link, i) => <span key={i}>{link}</span>)}
        </div>
      </header>

      {sections.map((section, si) => (
        <section key={si} className="ri-cv-section">
          <h2 className="ri-cv-section-title">{section.title}</h2>
          {section.entries?.map((entry, ei) => (
            <div key={ei} className="ri-cv-entry">
              <div className="ri-cv-entry-head">
                <div>
                  {entry.heading && <div className="ri-cv-entry-heading">{entry.heading}</div>}
                  {entry.subheading && <div className="ri-cv-entry-sub">{entry.subheading}</div>}
                </div>
                <div className="ri-cv-entry-meta">
                  {entry.dates && <span>{entry.dates}</span>}
                  {entry.location && <span>{entry.location}</span>}
                </div>
              </div>
              {entry.text && <p className="ri-cv-entry-text">{entry.text}</p>}
              {entry.bullets?.map((bullet, bi) => (
                <div key={bi} className="ri-cv-bullet">
                  <span className="ri-cv-bullet-marker">•</span>
                  <span>{bullet.text}</span>
                </div>
              ))}
            </div>
          ))}
        </section>
      ))}
    </div>
  );
}

function CoverLetterPreview({ content }) {
  const header = content?.header || {};
  const recipient = content?.recipient || {};
  const body = content?.body || {};

  return (
    <div className="ri-cl-preview">
      <div className="ri-cl-header">
        <div className="ri-cl-sender">
          <div className="ri-cl-name">{header.name || ''}</div>
          <div className="ri-cl-role">{header.professional_title || ''}</div>
          <div className="ri-cl-contact">
            {header.email && <div>{header.email}</div>}
            {header.phone && <div>{header.phone}</div>}
            {header.location && <div>{header.location}</div>}
          </div>
        </div>
        <div className="ri-cl-recipient">
          {recipient.company && <div>{recipient.company}</div>}
          {recipient.role && <div>{recipient.role}</div>}
          {recipient.address && <div>{recipient.address}</div>}
        </div>
      </div>

      {content.subject && <div className="ri-cl-subject">Re: {content.subject}</div>}
      {recipient.salutation && <p className="ri-cl-salutation">{recipient.salutation}</p>}

      <div className="ri-cl-body">
        {body.paragraphs?.map((para, i) => (
          <p key={i}>{para.text}</p>
        ))}
      </div>

      <div className="ri-cl-closing">
        <p>{body.closing || 'Sincerely,'}</p>
        <p>{header.name}</p>
      </div>
    </div>
  );
}

export default DocumentPreview;