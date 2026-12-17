import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { FilePlus2, FileText, Search } from 'lucide-react';
import { toast } from 'sonner';
import { careerApi, formatDate } from '../../services/career';
import { EmptyState, ErrorState, Spinner } from '../../components/career/ui';

export default function Documents() {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [filter, setFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [creating, setCreating] = useState(false);

  const load = useCallback(async (type = filter) => {
    setLoading(true);
    setError(null);
    try {
      const result = await careerApi.getDocuments(type ? { document_type: type } : {});
      setData(result);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => { load(''); }, []); // eslint-disable-line react-hooks/exhaustive-deps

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

  const visible = (data?.items || []).filter((document) => document.status !== 'archived');

  return (
    <div className="mx-auto max-w-[1100px]">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="career-section-title mb-2">Document studio</p>
          <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A]">CVs and letters you can stand behind.</h1>
          <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-[#5D6B7E]">
            Every document starts as a draft built from your actual profile facts. Edit it, preview it,
            approve it, then download or use it in an application.
          </p>
        </div>
        <button type="button" className="career-btn career-btn-primary" onClick={createMasterCv} disabled={creating}>
          <FilePlus2 size={16} />{creating ? 'Creating…' : 'New master CV'}
        </button>
      </div>

      <div className="mb-5 mt-7 flex flex-wrap gap-2">
        {[['', 'All documents'], ['cv', 'CVs'], ['cover_letter', 'Cover letters'], ['personal_statement', 'Statements']].map(([value, label]) => (
          <button key={value} type="button" className={`career-chip !px-4 !py-2 ${filter === value ? 'career-chip-navy' : 'career-chip-outline'}`} onClick={() => { setFilter(value); load(value); }}>
            {label}
          </button>
        ))}
      </div>

      {loading && <div className="flex justify-center py-20"><Spinner label="Loading your documents…" /></div>}
      {error && <ErrorState error={error} onRetry={() => load(filter)} />}
      {!loading && !error && visible.length === 0 && (
        <EmptyState
          title="No documents yet"
          description="Create a master CV now, or open an opportunity to generate a tailored CV and cover letter for that specific role."
          action={<Link to="/discover" className="career-btn career-btn-primary"><Search size={16} />Find an opportunity to tailor for</Link>}
          icon={FileText}
        />
      )}

      <div className="grid gap-4 md:grid-cols-2">
        {visible.map((document) => (
          <Link key={document.id} to={`/career/documents/${document.id}`} className="career-card career-card-hover p-5 no-underline">
            <div className="flex items-start justify-between gap-3">
              <div>
                <span className={`career-chip ${document.status === 'approved' ? 'career-chip-teal' : 'career-chip-orange'}`}>
                  {document.status === 'approved' ? 'Approved' : 'Draft'}
                </span>
                {document.is_primary && <span className="career-chip career-chip-navy ml-2">Master</span>}
              </div>
              <FileText size={20} className="text-[#5D6B7E]" />
            </div>
            <h2 className="career-display mt-3 text-lg leading-snug text-[#0B1C3A]">{document.title}</h2>
            <p className="mt-2 text-sm text-[#5D6B7E]">
              Version {document.version} · {document.document_type.replace('_', ' ')}
            </p>
            <p className="mt-1 text-xs text-[#5D6B7E]">Updated {formatDate(document.updated_at)}</p>
            {document.generation_notes && <p className="mt-3 line-clamp-2 text-xs leading-relaxed text-[#5D6B7E]">{document.generation_notes}</p>}
          </Link>
        ))}
      </div>
    </div>
  );
}
