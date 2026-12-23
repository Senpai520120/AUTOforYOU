'use client';
import Link from 'next/link';
import { useEffect, useState, type ReactNode } from 'react';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import LoadMore from '@/components/ui/LoadMore';
import LoadingState from '@/components/ui/LoadingState';
import { getErrorMessage } from '@/lib/errors';
import type { PaginatedResponse } from '@/lib/types';
import { useRequireAuth } from '@/lib/use-require-auth';
import { usePaginatedList } from '@/lib/usePaginatedList';

interface Props<T> {
  title: string;
  emptyTitle: string;
  fetchPage: (page: number) => Promise<PaginatedResponse<T>>;
  /** `act` runs a change and reloads the list. */
  render: (item: T, act: (action: () => Promise<unknown>) => void) => ReactNode;
  /** A block above the list; `reload` brings the list up to date after it has changed something. */
  before?: (reload: () => void) => ReactNode;
}

/** Cabinet list of requests, the same for the client and for the master. */
export default function RequestList<T extends { id: number }>({ title, emptyTitle, fetchPage, render, before }: Props<T>) {
  const { user, loading } = useRequireAuth();
  const list = usePaginatedList<T>(fetchPage);
  const { items, hasNext, busy, error, load } = list;
  const [actionError, setActionError] = useState('');

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  const act = async (action: () => Promise<unknown>) => {
    setActionError('');
    try {
      await action();
      load();
    } catch (e) {
      setActionError(getErrorMessage(e));
    }
  };

  if (loading || !user) return <LoadingState />;

  return (
    <div className="mx-auto max-w-2xl">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/me" className="hover:text-link">Кабінет</Link>
        <span>/</span>
        <span>{title}</span>
      </div>
      <h1 className="mb-4 text-xl font-medium text-foreground">{title}</h1>
      {actionError && <p role="alert" className="mb-4 text-sm text-destructive">{actionError}</p>}
      {before?.(load)}
      {busy ? <LoadingState />
        : error ? <ErrorState error={error} onRetry={load} />
        : items.length === 0 && !hasNext ? <EmptyState title={emptyTitle} />
        : (
          <ul className="space-y-3">
            {items.map(item => (
              <li key={item.id} data-testid="service-request" className="space-y-2 rounded-xl border border-border bg-card p-4">
                {render(item, act)}
              </li>
            ))}
          </ul>
        )}
      {!busy && !error && <LoadMore list={list} />}
    </div>
  );
}
