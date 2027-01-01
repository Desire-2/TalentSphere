import { useState } from 'react';
import { Check, ChevronDown, ChevronUp, X, AlertCircle, Info } from 'lucide-react';
import './ApprovalDialog.css';

export function ApprovalDialog({
  isOpen,
  onClose,
  onApprove,
  onReject,
  document,
  documentType,
  changes = [],
  explanations = [],
  originalDocument,
  generatedDocument,
}) {
  const [activeTab, setActiveTab] = useState('changes');
  const [expandedChanges, setExpandedChanges] = useState(new Set());

  if (!isOpen) return null;

  const handleOverlayClick = (e) => {
    if (e.target === e.currentTarget) onClose();
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Escape') onClose();
  };

  useEffect(() => {
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, []);

  const toggleChange = (changeId) => {
    setExpandedChanges(prev => {
      const next = new Set(prev);
      if (next.has(changeId)) next.delete(changeId);
      else next.add(changeId);
      return next;
    });
  };

  const acceptChange = (changeId) => {
    // Would call API to accept
  };

  const rejectChange = (changeId) => {
    // Would call API to reject
  };

  const changeTypeLabels = {
    CONTENT_ADDED: 'Added',
    CONTENT_MODIFIED: 'Modified',
    CONTENT_REMOVED: 'Removed',
    REORDERED: 'Reordered',
    REPHRASED: 'Rephrased',
    METRIC_ADDED: 'Metric Added',
    KEYWORD_ADDED: 'Keyword Added',
    SECTION_ADDED: 'Section Added',
    TEMPLATE_CHANGED: 'Template Changed',
  };

  const changeTypeColors = {
    CONTENT_ADDED: 'ri-change-added',
    CONTENT_MODIFIED: 'ri-change-modified',
    CONTENT_REMOVED: 'ri-change-removed',
    REORDERED: 'ri-change-reordered',
    REPHRASED: 'ri-change-rephrased',
    METRIC_ADDED: 'ri-change-metric',
    KEYWORD_ADDED: 'ri-change-keyword',
    SECTION_ADDED: 'ri-change-section',
    TEMPLATE_CHANGED: 'ri-change-template',
  };

  return (
    <div className="ri-approval-overlay" onClick={handleOverlayClick}>
      <div className="ri-approval-dialog" onClick={e => e.stopPropagation()}>
        <div className="ri-approval-header">
          <div className="ri-approval-title">
            <h2>Review & Approve {documentType === 'COVER_LETTER' ? 'Cover Letter' : 'CV'}</h2>
            <p>{document?.title || document?.name || 'Untitled Document'}</p>
          </div>
          <button type="button" className="ri-approval-close" onClick={onClose}>
            <X size={20} />
          </button>
        </div>

        <div className="ri-approval-tabs">
          <button
            type="button"
            className={`ri-approval-tab ${activeTab === 'changes' ? 'active' : ''}`}
            onClick={() => setActiveTab('changes')}
          >
            Changes ({changes.length})
          </button>
          <button
            type="button"
            className={`ri-approval-tab ${activeTab === 'explanations' ? 'active' : ''}`}
            onClick={() => setActiveTab('explanations')}
          >
            Explanations ({explanations.length})
          </button>
          <button
            type="button"
            className={`ri-approval-tab ${activeTab === 'comparison' ? 'active' : ''}`}
            onClick={() => setActiveTab('comparison')}
          >
            Compare
          </button>
        </div>

        <div className="ri-approval-content">
          {activeTab === 'changes' && (
            <div className="ri-changes-list">
              {changes.length === 0 ? (
                <div className="ri-empty-state">
                  <Info size={32} color="#3ECFB2" />
                  <p>No changes proposed. The generated document matches your current version.</p>
                </div>
              ) : (
                changes.map(change => (
                  <ChangeItem
                    key={change.change_id}
                    change={change}
                    isExpanded={expandedChanges.has(change.change_id)}
                    onToggle={() => toggleChange(change.change_id)}
                    onAccept={acceptChange}
                    onReject={rejectChange}
                    labels={changeTypeLabels}
                    colors={changeTypeColors}
                  />
                ))
              )}
            </div>
          )}

          {activeTab === 'explanations' && (
            <div className="ri-explanations-list">
              {explanations.length === 0 ? (
                <div className="ri-empty-state">
                  <Info size={32} color="#3ECFB2" />
                  <p>No detailed explanations available.</p>
                </div>
              ) : (
                explanations.map((exp, i) => (
                  <div key={i} className="ri-explanation-item">
                    <div className="ri-exp-header">
                      <span className="ri-exp-type">{exp.type || 'Change'}</span>
                      <span className="ri-exp-section">{exp.section || exp.change_id}</span>
                    </div>
                    <p className="ri-exp-desc">{exp.description}</p>
                    {exp.rationale && <p className="ri-exp-rationale">Why: {exp.rationale}</p>}
                    {exp.evidence_id && <p className="ri-exp-evidence">Evidence: {exp.evidence_id}</p>}
                  </div>
                ))
              )}
            </div>
          )}

          {activeTab === 'comparison' && (
            <div className="ri-comparison-view">
              <div className="ri-comparison-pane">
                <h4>Original</h4>
                <DocumentComparisonContent document={originalDocument} documentType={documentType} />
              </div>
              <div className="ri-comparison-pane">
                <h4>Generated</h4>
                <DocumentComparisonContent document={generatedDocument} documentType={documentType} />
              </div>
            </div>
          )}
        </div>

        <div className="ri-approval-footer">
          <button type="button" className="ri-btn ri-btn-outline ri-btn-lg" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="ri-btn ri-btn-outline ri-btn-lg" onClick={onReject}>
            Reject All Changes
          </button>
          <button type="button" className="ri-btn ri-btn-primary ri-btn-lg" onClick={onApprove}>
            Approve & Save
          </button>
        </div>
      </div>
    </div>
  );
}

function ChangeItem({ change, isExpanded, onToggle, onAccept, onReject, labels, colors }) {
  return (
    <div className="ri-change-item">
      <div className="ri-change-header" onClick={onToggle}>
        <span className={`ri-change-badge ${colors[change.change_type] || ''}`}>
          {labels[change.change_type] || change.change_type}
        </span>
        <span className="ri-change-section">{change.section.replace(/_/g, ' ')}</span>
        <span className="ri-change-field">{change.field}</span>
        <span className={`ri-change-status ${change.accepted === true ? 'accepted' : change.accepted === false ? 'rejected' : 'pending'}`}>
          {change.accepted === true ? 'Accepted' : change.accepted === false ? 'Rejected' : 'Pending'}
        </span>
        <button type="button" className="ri-change-toggle" onClick={onToggle}>
          {isExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>
      </div>

      {isExpanded && (
        <div className="ri-change-details">
          <div className="ri-change-field-row">
            <span className="ri-change-label">Rationale:</span>
            <span>{change.rationale}</span>
          </div>
          {change.evidence_id && (
            <div className="ri-change-field-row">
              <span className="ri-change-label">Evidence:</span>
              <span className="ri-evidence-id">{change.evidence_id}</span>
            </div>
          )}
          <div className="ri-change-diff">
            <div className="ri-diff-row">
              <span className="ri-diff-label">Before:</span>
              <pre className="ri-diff-value ri-diff-removed">{JSON.stringify(change.old_value, null, 2)}</pre>
            </div>
            <div className="ri-diff-row">
              <span className="ri-diff-label">After:</span>
              <pre className="ri-diff-value ri-diff-added">{JSON.stringify(change.new_value, null, 2)}</pre>
            </div>
          </div>
          <div className="ri-change-actions">
            {change.accepted === null && (
              <>
                <button type="button" className="ri-btn ri-btn-teal ri-btn-sm" onClick={() => { /* accept */ }}>
                  <Check size={14} /> Accept
                </button>
                <button type="button" className="ri-btn ri-btn-outline ri-btn-sm" onClick={() => { /* reject */ }}>
                  <X size={14} /> Reject
                </button>
              </>
            )}
            {change.accepted === true && <span className="ri-change-accepted">✓ Accepted</span>}
            {change.accepted === false && <span className="ri-change-rejected">✗ Rejected</span>}
          </div>
        </div>
      )}
    </div>
  );
}

function DocumentComparisonContent({ document, documentType }) {
  if (!document) {
    return <div className="ri-comparison-empty">No document to compare</div>;
  }

  const content = document?.structured_content || document?.content || {};
  const isCover = documentType === 'COVER_LETTER';

  if (isCover) {
    const body = content?.body || {};
    return (
      <div className="ri-cover-comparison">
        {body.paragraphs?.map((p, i) => <p key={i}>{p.text}</p>)}
      </div>
    );
  }

  const sections = content?.sections || [];
  return (
    <div className="ri-cv-comparison">
      {sections.map((section, si) => (
        <section key={si} className="ri-comp-section">
          <h4>{section.title}</h4>
          {section.entries?.map((entry, ei) => (
            <div key={ei} className="ri-comp-entry">
              <div className="ri-comp-entry-head">
                {entry.heading && <div className="ri-comp-heading">{entry.heading}</div>}
                {entry.subheading && <div className="ri-comp-sub">{entry.subheading}</div>}
              </div>
              {entry.text && <p>{entry.text}</p>}
              {entry.bullets?.map((b, bi) => (
                <div key={bi} className="ri-comp-bullet">• {b.text}</div>
              ))}
            </div>
          ))}
        </section>
      ))}
    </div>
  );
}

export default ApprovalDialog;