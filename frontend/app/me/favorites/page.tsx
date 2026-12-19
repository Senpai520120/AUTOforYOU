'use client';
import { CATALOG_LABEL } from '@/lib/labels';
import { useCallback, useEffect, useState } from 'react';
import { useRequireAuth } from '@/lib/use-require-auth';
import Link from 'next/link';
import Image from 'next/image';
import { isLocalMediaUrl } from '@/lib/media';
import { getFavorites, removeFavorite } from '@/api/favorites';
import type { FavoriteItem } from '@/lib/types';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import { getErrorMessage } from '@/lib/errors';
import { useC2C } from '@/components/c2c/C2CProvider';

const PLACEHOLDER =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='200' height='150' viewBox='0 0 200 150'%3E%3Crect width='200' height='150' fill='%23e2e8f0'/%3E%3Ctext x='50%25' y='50%25' dominant-baseline='middle' text-anchor='middle' font-size='12' fill='%2394a3b8'%3EФото відсутнє%3C/text%3E%3C/svg%3E";

export default function FavoritesPage() {
  const { user, loading } = useRequireAuth();
  const c2c = useC2C();
  const [items, setItems] = useState<FavoriteItem[]>([]);
  // Pagination: «show more» appends the next page; `page` is the last loaded one.
  const [page, setPage] = useState(1);
  const [hasNext, setHasNext] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(() => {
    setBusy(true);
    setError(null);
    void getFavorites()
      .then(d => { setItems(d.results); setPage(1); setHasNext(Boolean(d.next)); })
      .catch(setError)
      .finally(() => setBusy(false));
  }, []);

  const loadMore = async () => {
    setActionError(null);
    setLoadingMore(true);
    try {
      const d = await getFavorites(page + 1);
      // Dedupe by id: removals shift the pages, so the next page can repeat a loaded row.
      setItems(prev => [...prev, ...d.results.filter(n => !prev.some(p => p.id === n.id))]);
      setPage(page + 1);
      setHasNext(Boolean(d.next));
    } catch (e) {
      setActionError(getErrorMessage(e));
    } finally {
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  const remove = async (item: FavoriteItem) => {
    setActionError(null);
    try {
      await removeFavorite(item.listing_type, item.listing_id);
      setItems(prev => prev.filter(f => f.id !== item.id));
    } catch (e) {
      setActionError(getErrorMessage(e));
    }
  };

  if (loading || !user) return <LoadingState />;

  return (
    <div className="max-w-3xl mx-auto">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/me" className="hover:text-link">Кабінет</Link>
        <span>/</span>
        <span>Обране</span>
      </div>
      <h1 className="text-xl font-bold text-foreground mb-4">Обране</h1>

      {actionError && <p role="alert" className="mb-4 text-sm text-destructive bg-destructive/10 border border-destructive/40 rounded-lg px-3 py-2">{actionError}</p>}

      {busy ? (
        <LoadingState />
      ) : error ? (
        <ErrorState error={error} onRetry={load} />
      ) : items.length === 0 && !hasNext ? (
        <EmptyState
          icon="♡"
          title="Тут будуть збережені оголошення."
          action={c2c.enabled
            ? { label: `Переглянути ${CATALOG_LABEL} →`, href: '/ua' }
            : { label: 'Перейти до калькулятора →', href: '/calculator' }}
        />
      ) : (
        <ul className="grid gap-4">
          {items.map(item => item.unavailable ? (
            <li key={item.id} data-testid="favorite-unavailable" className="bg-muted/40 border border-dashed border-border rounded-xl px-4 py-3 flex items-center justify-between gap-4">
              <span className="text-sm text-muted-foreground">{item.unavailable_text}</span>
              <button
                onClick={() => remove(item)}
                className="text-xs text-muted-foreground hover:text-destructive transition-colors"
              >
                Прибрати
              </button>
            </li>
          ) : (
            <li key={item.id} className="bg-card border border-border rounded-xl overflow-hidden flex gap-4 hover:shadow-md transition-shadow">
              <Link href={item.url} className="flex-shrink-0 relative w-32 h-24 bg-muted">
                <Image
                  src={item.image_url || PLACEHOLDER}
                  alt={item.title}
                  fill
                  className="object-cover"
                  sizes="128px"
                  unoptimized={isLocalMediaUrl(item.image_url)}
                  onError={(e) => { (e.currentTarget as HTMLImageElement).src = PLACEHOLDER; }}
                />
              </Link>
              <div className="flex-1 py-3 pr-4 flex flex-col justify-between">
                <div>
                  <Link href={item.url} className="font-semibold text-foreground hover:text-link transition-colors text-sm">
                    {item.title}
                  </Link>
                  {item.price && (
                    <div className="text-sm text-muted-foreground mt-0.5">
                      {Number(item.price).toLocaleString('uk-UA')} {item.currency}
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-3 mt-2">
                  <Link
                    href={item.url}
                    className="text-xs text-link hover:underline"
                  >
                    Переглянути →
                  </Link>
                  <button
                    onClick={() => remove(item)}
                    className="text-xs text-muted-foreground hover:text-destructive transition-colors"
                  >
                    Прибрати
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {!busy && !error && hasNext && (
        <div className="mt-4 text-center">
          <button
            onClick={loadMore}
            disabled={loadingMore}
            className="min-h-11 px-6 rounded-md border border-border bg-card text-sm font-medium text-foreground hover:bg-secondary disabled:opacity-60"
          >
            {loadingMore ? 'Завантаження…' : 'Показати ще'}
          </button>
        </div>
      )}
    </div>
  );
}
