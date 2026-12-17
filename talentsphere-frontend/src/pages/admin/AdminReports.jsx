import { useCallback, useEffect, useState } from 'react';
import { toast } from 'sonner';
import { Card, CardContent, CardHeader, CardTitle } from '../../components/ui/card';
import { Button } from '../../components/ui/button';
import { Badge } from '../../components/ui/badge';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '../../components/ui/select';
import { adminService } from '../../services/admin';
import { AlertTriangle, CheckCircle, Eye, XCircle } from 'lucide-react';

export default function AdminReports() {
  const [reports, setReports] = useState([]);
  const [status, setStatus] = useState('open');
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await adminService.getReports({ status, page, per_page: 20 });
      setReports(res.reports || []);
      setTotalPages(res.pages || 1);
    } catch (err) {
      toast.error(err?.message || 'Failed to load reports');
      setReports([]);
    } finally {
      setLoading(false);
    }
  }, [status, page]);

  useEffect(() => { load(); }, [load]);

  const updateStatus = async (reportId, nextStatus) => {
    try {
      await adminService.updateReport(reportId, nextStatus);
      toast.success('Report updated');
      await load();
    } catch (err) {
      toast.error(err?.message || 'Failed to update report');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Opportunity reports</h1>
          <p className="text-sm text-slate-600">Moderation queue for candidate-reported job/scholarship issues (DB-backed).</p>
        </div>
        <div className="w-full sm:w-56">
          <Select value={status} onValueChange={(v) => { setStatus(v); setPage(1); }}>
            <SelectTrigger aria-label="Filter by status">
              <SelectValue placeholder="Status" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="open">Open</SelectItem>
              <SelectItem value="reviewed">Reviewed</SelectItem>
              <SelectItem value="dismissed">Dismissed</SelectItem>
              <SelectItem value="all">All</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-lg">
            <AlertTriangle className="h-5 w-5 text-amber-600" />
            Reports ({reports.length})
          </CardTitle>
        </CardHeader>
        <CardContent>
          {loading && <p className="text-sm text-slate-600">Loading reports…</p>}
          {!loading && reports.length === 0 && <p className="text-sm text-slate-600">No reports for this filter.</p>}
          {!loading && reports.length > 0 && (
            <div className="space-y-4">
              {reports.map((r) => (
                <div key={r.id} className="rounded-lg border border-slate-200 p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p className="text-sm font-semibold text-slate-900">
                        {r.opportunity_kind} #{r.opportunity_ref_id}
                      </p>
                      <p className="mt-1 text-sm text-slate-700">Reason: <span className="font-medium">{r.reason}</span></p>
                      {r.details && <p className="mt-1 text-sm text-slate-600">{r.details}</p>}
                      <p className="mt-2 text-xs text-slate-500">
                        Reported by: {r.reporter_email || `User #${r.reporter_id}`} · {r.created_at ? new Date(r.created_at).toLocaleString() : '—'}
                      </p>
                    </div>
                    <Badge variant={r.status === 'open' ? 'destructive' : r.status === 'reviewed' ? 'default' : 'secondary'}>
                      {r.status}
                    </Badge>
                  </div>
                  {r.status === 'open' && (
                    <div className="mt-4 flex flex-wrap gap-2">
                      <Button size="sm" variant="outline" onClick={() => updateStatus(r.id, 'reviewed')}>
                        <CheckCircle className="mr-1 h-4 w-4" />Mark reviewed
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => updateStatus(r.id, 'dismissed')}>
                        <XCircle className="mr-1 h-4 w-4" />Dismiss
                      </Button>
                    </div>
                  )}
                </div>
              ))}
              <div className="flex items-center justify-between pt-2 text-sm text-slate-600">
                <span>Page {page} of {totalPages}</span>
                <div className="flex gap-2">
                  <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
                  <Button size="sm" variant="outline" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>Next</Button>
                </div>
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
