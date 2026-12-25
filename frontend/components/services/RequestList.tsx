'use client';
import { useEffect, useState, type ReactNode } from 'react';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import LoadMore from '@/components/ui/LoadMore';
import LoadingState from '@/components/ui/LoadingState';
import { getErrorMessage } from '@/lib/errors';
import type { PaginatedResponse } from '@/lib/types';
import { useRequireAuth } from '@/lib/use-require-auth';
import { usePaginatedList } from '@/lib/usePaginatedList';
import { useSingleFlight } from '@/lib/use-single-flight';
import CabinetBackLink from '@/components/ui/CabinetBackLink';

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
  const { items, hasNext, busy, error, load, refresh } = list;
  const once = useSingleFlight();
  const [actionError, setActionError] = useState('');

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  // Without a spinner: the text started in another row stays. A list that cannot be read shows the error with a retry.
  const reload = () => refresh().catch(load);

  const act = (action: () => Promise<unknown>) => once(async () => {
    setActionError('');
    try {
      await action();
    } catch (e) {
      setActionError(getErrorMessage(e));
      return;
    }
    await reload();
  });

  if (loading || !user) return <LoadingState />;

  return (
    <div className="mx-auto max-w-2xl">
      <CabinetBackLink />
      <h1 className="mb-4 text-2xl font-medium text-foreground">{title}</h1>
      {actionError && <p role="alert" className="mb-4 text-sm text-destructive">{actionError}</p>}
      {before?.(reload)}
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
