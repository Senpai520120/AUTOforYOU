'use client';
import { AVAILABILITY_LABELS, CATALOG_LABEL } from '@/lib/labels';
import { useEffect, useState } from 'react';
import { useRequireAuth } from '@/lib/use-require-auth';
import Link from 'next/link';
import Image from 'next/image';
import { isLocalMediaUrl } from '@/lib/media';
import { getFavorites, removeFavorite } from '@/api/favorites';
import type { FavoriteItem } from '@/lib/types';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import LoadMore from '@/components/ui/LoadMore';
import { getErrorMessage } from '@/lib/errors';
import { usePaginatedList } from '@/lib/usePaginatedList';
import { useC2C } from '@/components/c2c/C2CProvider';
import { formatNumber } from '@/lib/format';

const PLACEHOLDER =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='200' height='150' viewBox='0 0 200 150'%3E%3Crect width='200' height='150' fill='%23e2e8f0'/%3E%3Ctext x='50%25' y='50%25' dominant-baseline='middle' text-anchor='middle' font-size='12' fill='%2394a3b8'%3EФото відсутнє%3C/text%3E%3C/svg%3E";

export default function FavoritesPage() {
  const { user, loading } = useRequireAuth();
  const c2c = useC2C();
  const list = usePaginatedList<FavoriteItem>(getFavorites, user ? `favorites:${user.id}` : undefined);
  const { items, setItems, hasNext, busy, error, load } = list;
  const [actionError, setActionError] = useState<string | null>(null);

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
      <h1 className="text-xl font-medium text-foreground mb-4">Обране</h1>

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
                  unoptimized={item.listing_type === 'imported' || isLocalMediaUrl(item.image_url)}
                  onError={(e) => { (e.currentTarget as HTMLImageElement).src = PLACEHOLDER; }}
                />
              </Link>
              <div className="flex-1 py-3 pr-4 flex flex-col justify-between">
                <div>
                  <Link href={item.url} className="font-medium text-foreground hover:text-link transition-colors text-sm">
                    {item.title}
                  </Link>
                  {item.availability !== 'active' && (
                    <p className="mt-0.5 text-sm font-medium text-destructive">{AVAILABILITY_LABELS[item.availability]}</p>
                  )}
                  {item.price && (
                    <div className="text-sm text-muted-foreground mt-0.5">
                      {formatNumber(item.price)} {item.currency}
                    </div>
                  )}
                  {item.price_drop && (
                    <p className="mt-0.5 text-sm font-medium text-success">
                      Ціна знизилась на {formatNumber(item.price_drop.difference)} {item.price_drop.currency}:{' '}
                      <span className="font-normal text-muted-foreground">
                        було <s>{formatNumber(item.price_drop.old_price)}</s>, стало {formatNumber(item.price_drop.new_price)}{' '}
                        {item.price_drop.currency}
                      </span>
                    </p>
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
      {!busy && !error && <LoadMore list={list} />}
    </div>
  );
}
