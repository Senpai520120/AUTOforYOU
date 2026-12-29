'use client';
import { useCallback, useEffect, useState } from 'react';
import { useRequireAuth } from '@/lib/use-require-auth';
import { listingsApi } from '@/api/listings';
import { Listing, PaginatedResponse } from '@/lib/types';
import ListingCard from '@/components/listings/ListingCard';
import DealersOnly from '@/components/dealers/DealersOnly';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import LoadingState from '@/components/ui/LoadingState';
import { ACCOUNT_MENU_LABELS } from '@/lib/labels';
import { Zap } from 'lucide-react';

export default function B2BPage() {
  const { user, loading } = useRequireAuth();
  const [data, setData] = useState<PaginatedResponse<Listing> | null>(null);
  const [fetching, setFetching] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const canAccess = user && (user.is_verified_dealer || user.is_admin_role);

  const load = useCallback(() => {
    setFetching(true);
    setError(null);
    // Without .catch a loading failure would be an unhandled rejection and an empty board "no lots".
    void listingsApi.b2bBoard({}).then(setData).catch(setError).finally(() => setFetching(false));
  }, []);

  useEffect(() => {
    if (!loading && user && !canAccess) { setFetching(false); return; }
    if (user && canAccess) {
      load();
    } else if (!loading) {
      setFetching(false);
    }
  }, [user, loading, canAccess, load]);

  if (loading || fetching) return <LoadingState />;

  if (!canAccess) return <Shell><DealersOnly title="Оптові лоти доступні перевіреним дилерам" /></Shell>;
  if (error) return <Shell><ErrorState error={error} onRetry={load} /></Shell>;

  const listings = data?.results ?? [];
  const express = listings.filter(l => l.is_express_buyout);
  const regular = listings.filter(l => !l.is_express_buyout);

  return (
    <Shell>
      {listings.length === 0 ? (
        <EmptyState title="Оптових лотів поки немає" />
      ) : (
        <>
          {express.length > 0 && (
            <section className="mb-8">
              <div className="flex items-center gap-2 mb-4">
                <Zap className="size-[18px] text-muted-foreground" strokeWidth={1.5} aria-hidden="true" />
                <h2 className="text-lg font-medium text-foreground">Терміновий викуп</h2>
                <span className="bg-warning/15 text-foreground text-xs px-2 py-0.5 rounded font-medium">{express.length} лот{express.length > 1 ? 'и' : ''}</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {express.map(l => <ListingCard key={l.id} listing={l} />)}
              </div>
            </section>
          )}

          {regular.length > 0 && (
            <section>
              <h2 className="text-lg font-medium text-foreground mb-4">Всі оптові лоти</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {regular.map(l => <ListingCard key={l.id} listing={l} />)}
              </div>
            </section>
          )}
        </>
      )}
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="max-w-5xl mx-auto">
      <CabinetBackLink />
      <h1 className="mb-6 text-2xl font-medium text-foreground">{ACCOUNT_MENU_LABELS.wholesale}</h1>
      {children}
    </div>
  );
}
