'use client';
import { useCallback, useEffect, useState } from 'react';
import { useRequireAuth } from '@/lib/use-require-auth';
import { listingsApi } from '@/api/listings';
import { Listing, PaginatedResponse } from '@/lib/types';
import ListingCard from '@/components/listings/ListingCard';
import Spinner from '@/components/ui/Spinner';
import ErrorState from '@/components/ui/ErrorState';
import Link from 'next/link';
import { Lock, Zap } from 'lucide-react';

export default function B2BPage() {
  const { user, loading } = useRequireAuth();
  const [data, setData] = useState<PaginatedResponse<Listing> | null>(null);
  const [fetching, setFetching] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const canAccess = user && (user.is_verified_dealer || user.is_admin_role);

  const load = useCallback(() => {
    setFetching(true);
    setError(null);
    // Без .catch збій завантаження був би unhandled rejection і порожньою дошкою «лотів немає».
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

  if (loading || fetching) return <div className="flex justify-center py-20"><Spinner /></div>;

  if (!canAccess) {
    return (
      <div className="max-w-xl mx-auto text-center py-24">
        <Lock className="mx-auto mb-4 size-10 text-muted-foreground" strokeWidth={1.5} aria-hidden="true" />
        <h1 className="text-2xl font-medium text-foreground mb-3">Доступ обмежено</h1>
        <p className="text-muted-foreground mb-2">B2B-дошка доступна лише для верифікованих перекупників.</p>
        <p className="text-muted-foreground text-sm mb-6">Доступ відкривається менеджером.</p>
        <div className="flex flex-col sm:flex-row gap-3 justify-center">
          <Link href="/me" className="bg-primary text-primary-foreground px-6 py-2.5 rounded-xl font-medium hover:bg-primary/90 transition-colors">
            До кабінету
          </Link>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="max-w-5xl mx-auto">
        <h1 className="text-2xl font-medium text-foreground mb-6">B2B-дошка</h1>
        <ErrorState error={error} onRetry={load} />
      </div>
    );
  }

  const listings = data?.results ?? [];
  const express = listings.filter(l => l.is_express_buyout);
  const regular = listings.filter(l => !l.is_express_buyout);

  return (
    <div className="max-w-5xl mx-auto">
      <div className="mb-6">
        <h1 className="text-2xl font-medium text-foreground">B2B-дошка</h1>
        <p className="text-muted-foreground text-sm mt-1">Оптові лоти — лише для верифікованих перекупників</p>
      </div>

      {listings.length === 0 ? (
        <div className="text-center py-20 text-muted-foreground">
          <p className="text-lg">Оптових лотів поки немає</p>
        </div>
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
    </div>
  );
}
