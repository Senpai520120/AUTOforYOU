'use client';
import { useCallback, useEffect, useState } from 'react';
import { useRequireAuth } from '@/lib/use-require-auth';
import { safeNext } from '@/lib/safe-next';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { getNotifications, markRead, markAllRead } from '@/api/notifications';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import { getErrorMessage } from '@/lib/errors';
import { timeAgo } from '@/lib/format';
import type { AppNotification } from '@/lib/types';
import { Bell, CircleCheck, CircleX, Clock, MessageSquare, type LucideIcon } from 'lucide-react';

const TYPE_ICON: Record<string, LucideIcon> = {
  new_message: MessageSquare,
  listing_approved: CircleCheck,
  listing_rejected: CircleX,
  listing_expiring: Clock,
  saved_search_match: Bell,
};

export default function NotificationsPage() {
  const { user, loading } = useRequireAuth();
  const router = useRouter();
  const [items, setItems] = useState<AppNotification[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);

  const load = useCallback(() => {
    setBusy(true);
    setError(null);
    void getNotifications(1)
      .then(data => { setItems(data.results); setPage(1); setHasMore(Boolean(data.next)); })
      .catch(setError)
      .finally(() => setBusy(false));
  }, []);

  // 06-C7: пагінація замість обрізання до 50.
  const loadMore = async () => {
    setLoadingMore(true);
    setActionError(null);
    try {
      const data = await getNotifications(page + 1);
      setItems(prev => [...prev, ...data.results.filter(n => !prev.some(p => p.id === n.id))]);
      setPage(page + 1);
      setHasMore(Boolean(data.next));
    } catch (e) {
      setActionError(getErrorMessage(e));
    } finally {
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  const handleClick = async (item: AppNotification) => {
    setActionError(null);
    if (!item.is_read) {
      try {
        await markRead(item.id);
        setItems(prev => prev.map(n => n.id === item.id ? { ...n, is_read: true } : n));
      } catch (e) {
        setActionError(getErrorMessage(e));
        return;
      }
    }
    // link приходить з даних; тільки шлях сайту, без open-redirect (10-S7, 08-S12).
    if (item.link) router.push(safeNext(item.link, '/me/notifications'));
  };

  const handleMarkAll = async () => {
    setActionError(null);
    try {
      await markAllRead();
      setItems(prev => prev.map(n => ({ ...n, is_read: true })));
    } catch (e) {
      setActionError(getErrorMessage(e));
    }
  };

  if (loading || !user) return <LoadingState />;

  const unread = items.filter(n => !n.is_read).length;

  return (
    <div className="max-w-2xl mx-auto">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/me" className="hover:text-link">Кабінет</Link>
        <span>/</span>
        <span>Сповіщення</span>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 mb-4">
        <h1 className="text-xl font-medium text-foreground">Сповіщення</h1>
        <Link href="/me/notifications/settings" className="mr-auto text-sm text-link hover:underline">Налаштування</Link>
        {unread > 0 && (
          <button
            onClick={handleMarkAll}
            className="text-xs text-link hover:underline"
          >
            Позначити всі прочитаними
          </button>
        )}
      </div>

      {actionError && <p role="alert" className="mb-4 text-sm text-destructive bg-destructive/10 border border-destructive/40 rounded-lg px-3 py-2">{actionError}</p>}

      {busy ? (
        <LoadingState />
      ) : error ? (
        <ErrorState error={error} onRetry={load} />
      ) : items.length === 0 ? (
        <EmptyState icon={<Bell className="size-6" strokeWidth={1.5} />} title="Немає сповіщень" hint="Сюди прийдуть відповіді продавців і нові авто за збереженими пошуками." action={{ label: 'Зберегти пошук у каталозі', href: '/ua' }} />
      ) : (
        <ul className="space-y-2">
          {items.map(item => (
            <li key={item.id}>
              <button
                onClick={() => handleClick(item)}
                className={`w-full text-left rounded-xl border px-4 py-3 transition-colors hover:border-link/40 ${
                  item.is_read
                    ? 'bg-card border-border text-muted-foreground'
                    : 'bg-link/10 border-link/40 text-foreground'
                }`}
              >
                <div className="flex items-start gap-3">
                  {(() => { const Icon = TYPE_ICON[item.type] ?? Bell; return <Icon className="mt-0.5 size-[18px] shrink-0 text-muted-foreground" strokeWidth={1.5} aria-hidden="true" />; })()}
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-sm truncate">{item.title}</span>
                      {!item.is_read && (
                        <span className="w-2 h-2 rounded-full bg-primary flex-shrink-0" />
                      )}
                    </div>
                    {item.text && (
                      <p className="text-xs text-muted-foreground mt-0.5 truncate">{item.text}</p>
                    )}
                    <p className="text-xs text-muted-foreground mt-0.5">{timeAgo(item.created_at)}</p>
                  </div>
                </div>
              </button>
            </li>
          ))}
          {hasMore && (
            <li className="text-center pt-2">
              <button type="button" onClick={loadMore} disabled={loadingMore}
                className="text-sm text-link hover:underline disabled:opacity-50">
                {loadingMore ? 'Завантаження…' : 'Показати ще'}
              </button>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
