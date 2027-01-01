import { useMemo, useState } from 'react';
import { Check, ChevronLeft, ChevronRight, Eye, Layout } from 'lucide-react';
import { resumeIntelligenceService } from '../../services/resumeIntelligenceService';
import './TemplateGallery.css';

const PREVIEW_SIZES = ['mobile', 'tablet', 'desktop'];

export function TemplateGallery({
  selectedTemplate,
  onSelect,
  documentType = 'RESUME',
  documentContent,
  readOnly = false,
}) {
  const [templates, setTemplates] = useState([]);
  const [loading, setLoading] = useState(true);
  const [previewSize, setPreviewSize] = useState('desktop');
  const [previewTemplate, setPreviewTemplate] = useState(null);
  const [showFullPreview, setShowFullPreview] = useState(false);

  useEffect(() => {
    loadTemplates();
  }, [documentType]);

  const loadTemplates = async () => {
    setLoading(true);
    try {
      const res = await resumeIntelligenceService.getTemplates();
      const items = res?.templates || res?.items || [];
      // Filter for document type appropriate templates
      const filtered = items.filter(t => {
        if (documentType === 'COVER_LETTER') return true; // All templates work for cover letters
        return true; // All templates work for CVs
      });
      setTemplates(filtered);
      if (!selectedTemplate && filtered.length > 0) {
        setPreviewTemplate(filtered[0]);
      }
    } catch (e) {
      console.error('Failed to load templates:', e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (selectedTemplate) {
      const found = templates.find(t => t.key === selectedTemplate || t.template_key === selectedTemplate);
      if (found) setPreviewTemplate(found);
    }
  }, [selectedTemplate, templates]);

  const handleSelect = (template) => {
    if (onSelect) onSelect(template.key || template.template_key);
  };

  const getPreviewStyle = (template) => {
    const accent = template.accent_color || '#0F766E';
    const grayscale = template.grayscale;
    return {
      '--preview-accent': accent,
      '--preview-grayscale': grayscale ? '1' : '0',
    };
  };

  const formatNames = template => [
    template.label,
    template.grayscale ? 'Grayscale' : 'Color',
    template.ats_friendly ? 'ATS-safe' : 'Standard',
  ].filter(Boolean).join(' · ');

  if (loading) {
    return <div className="ri-template-gallery-loading">Loading templates…</div>;
  }

  return (
    <div className="ri-template-gallery">
      <div className="ri-template-gallery-header">
        <h3>Choose a Design</h3>
        <p className="ri-template-gallery-sub">Select a professional design family. All templates are ATS-friendly and single-column.</p>
      </div>

      <div className="ri-template-gallery-preview">
        <div className="ri-preview-size-selector">
          {PREVIEW_SIZES.map(size => (
            <button
              key={size}
              type="button"
              className={`ri-size-btn ${previewSize === size ? 'active' : ''}`}
              onClick={() => setPreviewSize(size)}
              title={size.charAt(0).toUpperCase() + size.slice(1)}
            >
              {size === 'mobile' && <Layout size={14} />}
              {size === 'tablet' && <Layout size={14} />}
              {size === 'desktop' && <Layout size={14} />}
            </button>
          ))}
        </div>

        <div
          className={`ri-template-preview ${previewSize}`}
          style={previewTemplate ? getPreviewStyle(previewTemplate) : {}}
        >
          {previewTemplate && (
            <TemplatePreviewCard
              template={previewTemplate}
              documentType={documentType}
              content={documentContent}
            />
          )}
        </div>

        {showFullPreview && previewTemplate && (
          <div className="ri-full-preview-overlay" onClick={() => setShowFullPreview(false)}>
            <div className="ri-full-preview" onClick={e => e.stopPropagation()}>
              <button type="button" className="ri-full-preview-close" onClick={() => setShowFullPreview(false)}><X size={20} /></button>
              <TemplatePreviewCard
                template={previewTemplate}
                documentType={documentType}
                content={documentContent}
                fullSize
              />
            </div>
          )}
        )}
      </div>

      <div className="ri-template-grid">
        {templates.map(template => (
          <button
            key={template.key || template.template_key}
            type="button"
            className={`ri-template-card ${selectedTemplate === (template.key || template.template_key) ? 'selected' : ''}`}
            onClick={() => handleSelect(template)}
            disabled={readOnly}
            style={getPreviewStyle(template)}
          >
            <div className="ri-template-thumb">
              <MiniTemplatePreview template={template} />
            </div>
            <div className="ri-template-info">
              <div className="ri-template-name">{template.label}</div>
              <div className="ri-template-tags">
                {formatNames(template).split(' · ').map((tag, i) => (
                  <span key={i} className="ri-template-tag">{tag}</span>
                ))}
              </div>
              <div className="ri-template-desc">{template.description}</div>
            </div>
            {selectedTemplate === (template.key || template.template_key) && (
              <Check className="ri-template-check" size={20} />
            )}
          </button>
        ))}
      </div>

      {previewTemplate && (
        <div className="ri-template-actions">
          <button
            type="button"
            className="ri-btn ri-btn-outline"
            onClick={() => setShowFullPreview(true)}
          >
            <Eye size={14} /> Full Preview
          </button>
          {selectedTemplate !== (previewTemplate.key || previewTemplate.template_key) && (
            <button
              type="button"
              className="ri-btn ri-btn-primary"
              onClick={() => handleSelect(previewTemplate)}
              disabled={readOnly}
            >
              Select This Design
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function TemplatePreviewCard({ template, documentType, content, fullSize }) {
  const accent = template.accent_color || '#0F766E';
  const grayscale = template.grayscale;
  const style = {
    '--preview-accent': accent,
    '--preview-grayscale': grayscale ? '1' : '0',
  };

  const header = content?.header || {};
  const sections = content?.sections || [];
  const isCover = documentType === 'COVER_LETTER';

  return (
    <div className={`ri-preview-card ${fullSize ? 'full-size' : ''}`} style={style}>
      <header className={`ri-preview-header ${template.layout?.header_style || 'accent_rule'}`}>
        <h1 className="ri-preview-name">{header.name || 'Candidate Name'}</h1>
        <div className="ri-preview-role">{header.professional_title || 'Professional Title'}</div>
        <div className="ri-preview-contact">
          {header.email && <span>{header.email}</span>}
          {header.phone && <span>{header.phone}</span>}
          {header.location && <span>{header.location}</span>}
        </div>
      </header>

      {isCover ? (
        <div className="ri-preview-cover">
          <p><strong>Re:</strong> Application for Position</p>
          <p>Dear Hiring Manager,</p>
          <p>Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua.</p>
          <p>Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat.</p>
          <p>Sincerely,<br/>{header.name || 'Candidate Name'}</p>
        </div>
      ) : (
        <div className="ri-preview-sections">
          {sections.slice(0, 3).map((section, i) => (
            <section key={i} className="ri-preview-section">
              <h2 className={`ri-preview-section-title ${template.layout?.section_title_style || 'underline'}`}>{section.title}</h2>
              {section.entries?.slice(0, 2).map((entry, j) => (
                <div key={j} className="ri-preview-entry">
                  <div className="ri-preview-entry-head">
                    <div>
                      {entry.heading && <div className="ri-preview-entry-heading">{entry.heading}</div>}
                      {entry.subheading && <div className="ri-preview-entry-sub">{entry.subheading}</div>}
                    </div>
                    <div className="ri-preview-entry-meta">
                      {entry.dates && <span>{entry.dates}</span>}
                      {entry.location && <span>{entry.location}</span>}
                    </div>
                  </div>
                  {entry.text && <p className="ri-preview-entry-text">{entry.text}</p>}
                  {entry.bullets?.slice(0, 2).map((bullet, k) => (
                    <div key={k} className="ri-preview-bullet">• {bullet.text}</div>
                  ))}
                </div>
              ))}
            </section>
          ))}
          {sections.length > 3 && <div className="ri-preview-more">+ {sections.length - 3} more sections</div>}
        </div>
      )}
    </div>
  );
}

function MiniTemplatePreview({ template }) {
  const accent = template.accent_color || '#0F766E';
  const grayscale = template.grayscale;
  const style = { '--preview-accent': accent, '--preview-grayscale': grayscale ? '1' : '0' };

  return (
    <div className="ri-mini-preview" style={style}>
      <div className="ri-mini-header" style={{ borderBottomColor: grayscale ? '#333' : accent }}>
        <div className="ri-mini-name-block"></div>
        <div className="ri-mini-role-block"></div>
        <div className="ri-mini-contact-block"></div>
      </div>
      <div className="ri-mini-sections">
        {[1, 2, 3].map(i => (
          <div key={i} className="ri-mini-section">
            <div className="ri-mini-section-title"></div>
            <div className="ri-mini-lines">
              <div></div>
              <div></div>
              <div style={{ width: '60%' }}></div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export default TemplateGallery;