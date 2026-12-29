'use client';
import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { useRequireAuth } from '@/lib/use-require-auth';
import { localApi } from '@/api/local';
import { ApiError } from '@/api/client';
import { LocalListing } from '@/lib/types';
import LocalListingForm from '@/components/local/LocalListingForm';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';

export default function EditLocalListingPage() {
  const { user, loading } = useRequireAuth();
  const params = useParams();
  // 0 for an address that is not a number: there is no such ad and nothing to ask the server for.
  const id = /^\d+$/.test(String(params.id)) ? Number(params.id) : 0;

  const [listing, setListing] = useState<LocalListing | null>(null);
  const [fetching, setFetching] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(() => {
    setFetching(true);
    setError(null);
    // 10-Q1: the owner endpoint returns their phone; someone else's listing — 404 (10-S5).
    void localApi.ownerDetail(id).then(setListing).catch(setError).finally(() => setFetching(false));
  }, [id]);

  useEffect(() => {
    if (user && id) load();
  }, [user, id, load]);

  if (loading || !user || (id && fetching)) return <LoadingState />;

  if (!id || (error instanceof ApiError && (error.status === 404 || error.status === 403))) {
    return (
      <EmptyState
        title="Оголошення не знайдено або ви не власник"
        hint="Редагувати можна лише власні оголошення."
        action={{ label: 'Мої оголошення', href: '/me/local-listings' }}
      />
    );
  }
  if (error) return <ErrorState error={error} onRetry={load} />;
  if (!listing) return null;

  return (
    <div className="max-w-2xl mx-auto">
      <h1 className="text-2xl font-medium text-foreground mb-2">Редагувати оголошення</h1>
      <p className="text-sm text-muted-foreground mb-8">{listing.make} {listing.model} {listing.year}</p>
      <LocalListingForm initial={listing} listingId={id} />
    </div>
  );
}
