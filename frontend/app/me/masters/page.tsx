'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { servicesApi } from '@/api/services';
import MasterPhone from '@/components/services/MasterPhone';
import ProCard from '@/components/services/ProCard';
import { Button } from '@/components/shadcn/button';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import LoadMore from '@/components/ui/LoadMore';
import LoadingState from '@/components/ui/LoadingState';
import { getErrorMessage } from '@/lib/errors';
import type { SavedMaster } from '@/lib/services';
import { useRequireAuth } from '@/lib/use-require-auth';
import { usePaginatedList } from '@/lib/usePaginatedList';

export default function SavedMastersPage() {
  const { user, loading } = useRequireAuth();
  const list = usePaginatedList<SavedMaster>(servicesApi.saved);
  const { items, setItems, hasNext, busy, error, load } = list;
  const [actionError, setActionError] = useState('');

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  const remove = async (id: number) => {
    setActionError('');
    try {
      await servicesApi.removeSaved(id);
      setItems(prev => prev.filter(row => row.id !== id));
    } catch (e) {
      setActionError(getErrorMessage(e));
    }
  };

  if (loading || !user) return <LoadingState />;

  const removeButton = (id: number) => (
    <Button type="button" variant="ghost" onClick={() => void remove(id)}>Прибрати</Button>
  );

  return (
    <div className="mx-auto max-w-2xl">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/me" className="hover:text-link">Кабінет</Link>
        <span>/</span>
        <span>Мої майстри</span>
      </div>
      <h1 className="mb-4 text-xl font-medium text-foreground">Мої майстри</h1>
      {actionError && <p role="alert" className="mb-4 text-sm text-destructive">{actionError}</p>}
      {busy ? <LoadingState />
        : error ? <ErrorState error={error} onRetry={load} />
        : items.length === 0 && !hasNext ? (
          <EmptyState title="Ви ще не зберегли жодного майстра"
            hint="Натисніть «Зберегти» на картці майстра, щоб не загубити його."
            action={{ label: 'Знайти майстра', href: '/services' }} />
        ) : (
          <ul className="space-y-3">
            {items.map(({ id, master }) => (
              <li key={id}>
                {master ? (
                  <ProCard pro={master} actions={(
                    <>
                      <MasterPhone proId={master.id} />
                      <Button asChild variant="outline">
                        <Link href={`/services/pro/${master.id}#pro-request`}>Залишити заявку</Link>
                      </Button>
                      {removeButton(id)}
                    </>
                  )} />
                ) : (
                  <div data-testid="master-unavailable"
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-dashed border-border bg-muted/40 px-4 py-3">
                    <p className="text-sm text-muted-foreground">Майстер більше недоступний</p>
                    {removeButton(id)}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      {!busy && !error && <LoadMore list={list} />}
    </div>
  );
}
