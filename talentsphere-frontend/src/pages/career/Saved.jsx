import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bookmark, Search } from 'lucide-react';
import { toast } from 'sonner';
import { careerApi } from '../../services/career';
import { EmptyState, ErrorState, OpportunityCard, Spinner } from '../../components/career/ui';

export default function Saved() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await careerApi.getSaved());
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  return (
    <div className="mx-auto max-w-[1100px]">
      <p className="career-section-title mb-2">Your shortlist</p>
      <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A]">Saved opportunities</h1>
      <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-[#5D6B7E]">
        Keep the roles and programmes you are considering in one place. Closed opportunities are removed automatically
        rather than presented as still open.
      </p>

      <div className="mt-8">
        {loading && <div className="flex justify-center py-20"><Spinner label="Loading your shortlist…" /></div>}
        {error && <ErrorState error={error} onRetry={load} />}
        {!loading && !error && data?.items?.length === 0 && (
          <EmptyState
            title="Your shortlist is empty"
            description="Save an opportunity while you compare it with others. It will stay here with its deadline and match information."
            action={<Link to="/discover" className="career-btn career-btn-primary"><Search size={16} />Discover opportunities</Link>}
            icon={Bookmark}
          />
        )}
        <div className="grid gap-4 md:grid-cols-2">
          {data?.items?.map((item) => (
            <OpportunityCard key={item.id} item={item} onSaveChange={(saved, err) => {
              if (err) return toast.error(err.message);
              if (!saved) {
                setData((current) => ({ ...current, items: current.items.filter((entry) => entry.id !== item.id), total: current.total - 1 }));
                toast.success('Removed from your shortlist.');
              }
            }} />
          ))}
        </div>
      </div>
    </div>
  );
}
