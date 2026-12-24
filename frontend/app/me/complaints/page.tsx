'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { Flag } from 'lucide-react';
import { reportsApi } from '@/api/reports';
import { useRequireAuth } from '@/lib/use-require-auth';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import { getErrorMessage } from '@/lib/errors';
import { formatDate } from '@/lib/format';
import type { MyReport } from '@/lib/types';

const STATE_TEXT: Record<MyReport['state'], string> = {
  new: 'Нова: ще не перевірена',
  helped: 'Перевірена: скарга допомогла',
  no_violation: 'Перевірена: порушень не знайдено',
  checked: 'Перевірена',
};

const KINDS: Record<MyReport['target']['kind'], { name: string; unavailable: string }> = {
  listing: { name: 'Оголошення', unavailable: 'Оголошення більше недоступне' },
  user: { name: 'Користувач', unavailable: 'Користувач більше недоступний' },
  review: { name: 'Відгук про майстра', unavailable: 'Відгук більше недоступний' },
  request: { name: 'Заявка клієнта', unavailable: 'Заявка більше недоступна' },
};

function Target({ target }: { target: MyReport['target'] }) {
  const kind = KINDS[target.kind];
  if (!target.available) return <p className="font-medium text-muted-foreground">{kind.unavailable}</p>;
  const text = target.title ? `${kind.name}: ${target.title}` : kind.name;
  return (
    <p className="font-medium text-foreground break-words">
      {target.url ? <Link href={target.url} className="text-link hover:underline">{text}</Link> : text}
    </p>
  );
}

export default function ComplaintsPage() {
  const { user, loading } = useRequireAuth();
  const [items, setItems] = useState<MyReport[]>([]);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [moreError, setMoreError] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);

  const load = useCallback(() => {
    setBusy(true);
    setError(null);
    void reportsApi.mine(1)
      .then(data => { setItems(data.results); setPage(1); setHasMore(Boolean(data.next)); })
      .catch(setError)
      .finally(() => setBusy(false));
  }, []);

  const loadMore = async () => {
    setLoadingMore(true);
    setMoreError(null);
    try {
      const data = await reportsApi.mine(page + 1);
      setItems(prev => [...prev, ...data.results.filter(n => !prev.some(p => p.id === n.id))]);
      setPage(page + 1);
      setHasMore(Boolean(data.next));
    } catch (e) {
      setMoreError(getErrorMessage(e));
    } finally {
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  if (loading || !user) return <LoadingState />;

  return (
    <div className="max-w-2xl mx-auto">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/me" className="hover:text-link">Кабінет</Link>
        <span>/</span>
        <span>Мої скарги</span>
      </div>
      <h1 className="text-xl font-medium text-foreground mb-4">Мої скарги</h1>

      {busy ? (
        <LoadingState />
      ) : error ? (
        <ErrorState error={error} onRetry={load} />
      ) : items.length === 0 ? (
        <EmptyState icon={<Flag className="size-6" strokeWidth={1.5} />} title="Ви ще не подавали скарг"
          hint="Поскаржитися можна зі сторінки оголошення, продавця або з діалогу." action={{ label: 'Відкрити каталог', href: '/ua' }} />
      ) : (
        <ul className="space-y-2">
          {items.map(item => (
            <li key={item.id} className="rounded-xl border border-border bg-card px-4 py-3 text-sm">
              <Target target={item.target} />
              <p className="mt-1 text-muted-foreground">Причина: {item.reason_label}</p>
              <p className="text-muted-foreground">Подана: {formatDate(item.created_at)}</p>
              <p className="mt-1 text-foreground">{STATE_TEXT[item.state]}</p>
            </li>
          ))}
        </ul>
      )}

      {moreError && <p role="alert" className="mt-3 text-sm text-destructive">{moreError}</p>}
      {!busy && !error && hasMore && (
        <div className="text-center pt-3">
          <button type="button" onClick={loadMore} disabled={loadingMore}
            className="text-sm text-link hover:underline disabled:opacity-50">
            {loadingMore ? 'Завантаження…' : 'Показати ще'}
          </button>
        </div>
      )}
    </div>
  );
}
