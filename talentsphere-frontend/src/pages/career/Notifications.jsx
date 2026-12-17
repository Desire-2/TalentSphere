import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell, CheckCheck, ChevronLeft, ChevronRight } from 'lucide-react';
import { toast } from 'sonner';
import { careerApi, formatDate } from '../../services/career';
import { EmptyState, ErrorState, Spinner } from '../../components/career/ui';

export default function Notifications() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [page, setPage] = useState(1);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await careerApi.getNotifications({ page, per_page: 20 }));
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [page]);

  useEffect(() => { load(); }, [load]);

  const markAll = async () => {
    try {
      await careerApi.markAllNotificationsRead();
      toast.success('All notifications marked as read.');
      await load();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const markRead = async (notification) => {
    if (notification.is_read) return;
    try {
      await careerApi.markNotificationRead(notification.id);
      setData((current) => ({
        ...current,
        unread_count: Math.max(0, current.unread_count - 1),
        notifications: current.notifications.map((item) => item.id === notification.id ? { ...item, is_read: true } : item),
      }));
    } catch (err) {
      toast.error(err.message);
    }
  };

  return (
    <div className="mx-auto max-w-[820px]">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="career-section-title mb-2">Notifications</p>
          <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A]">Updates about your actual records.</h1>
          <p className="mt-3 text-[15px] text-[#5D6B7E]">{data?.unread_count ?? 0} unread notifications</p>
        </div>
        {data?.unread_count > 0 && (
          <button type="button" className="career-btn career-btn-outline career-btn-sm" onClick={markAll}>
            <CheckCheck size={15} />Mark all read
          </button>
        )}
      </div>

      <div className="mt-7">
        {loading && <div className="flex justify-center py-20"><Spinner label="Loading notifications…" /></div>}
        {error && <ErrorState error={error} onRetry={load} />}
        {!loading && !error && data?.notifications?.length === 0 && (
          <EmptyState title="No notifications yet" description="Application decisions, deadline reminders and system updates will appear here when they really happen." icon={Bell} />
        )}
        <div className="space-y-3">
          {data?.notifications?.map((notification) => (
            <div
              key={notification.id}
              className={`career-card block w-full p-5 text-left ${notification.is_read ? 'opacity-75' : 'border-[#B9E8DC]'}`}
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <span className="career-chip career-chip-navy">{notification.notification_type?.replace(/_/g, ' ') || 'Update'}</span>
                  <h2 className="mt-2 text-[15px] font-semibold text-[#0B1C3A]">{notification.title}</h2>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  {!notification.is_read && <span className="h-2 w-2 rounded-full bg-[#3ECFB2]" aria-label="Unread" />}
                  {!notification.is_read && (
                    <button type="button" className="career-btn career-btn-ghost career-btn-sm" onClick={() => markRead(notification)}>
                      Mark read
                    </button>
                  )}
                </div>
              </div>
              <p className="mt-2 text-sm leading-relaxed text-[#5D6B7E]">{notification.message}</p>
              <div className="mt-3 flex items-center justify-between gap-3">
                <span className="text-xs text-[#5D6B7E]">{formatDate(notification.created_at)}</span>
                {notification.related_job && <Link to={`/discover/job/${notification.related_job.id}`} className="text-xs font-semibold text-[#1F9C86]">View opportunity</Link>}
              </div>
            </div>
          ))}
        </div>
        {data?.pagination?.pages > 1 && (
          <div className="mt-6 flex items-center justify-between gap-3 border-t border-[#E3E1DC] pt-4">
            <span className="text-xs text-[#5D6370]">
              Page {data.pagination.page} of {data.pagination.pages} · {data.pagination.total} notifications
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                className="career-btn career-btn-outline career-btn-sm"
                disabled={page <= 1 || loading}
                onClick={() => setPage((value) => Math.max(1, value - 1))}
              >
                <ChevronLeft size={15} />Newer
              </button>
              <button
                type="button"
                className="career-btn career-btn-outline career-btn-sm"
                disabled={!data.pagination.has_next || loading}
                onClick={() => setPage((value) => value + 1)}
              >
                Older<ChevronRight size={15} />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
