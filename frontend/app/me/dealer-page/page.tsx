'use client';
import { useCallback, useEffect, useState } from 'react';
import { dealerPageApi } from '@/api/dealers';
import DealerPageForm from '@/components/dealers/DealerPageForm';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import LoadingState from '@/components/ui/LoadingState';
import { ApiError } from '@/lib/errors';
import { DEALER_PAGE_LABEL } from '@/lib/labels';
import type { MyDealerPage } from '@/lib/types';
import { useRequireAuth } from '@/lib/use-require-auth';
import CabinetBackLink from '@/components/ui/CabinetBackLink';

/** A dealer without a saved page: the server creates it on the first save. */
const EMPTY_PAGE: MyDealerPage = {
  name: '', description: '', city: null, city_option: null, address: '', working_hours: '', logo: null,
  status: 'draft', moderation_comment: '', missing: ['name', 'city'], public_slug: null, has_phone: true,
};

async function loadPage(): Promise<MyDealerPage> {
  try {
    return await dealerPageApi.mine();
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return EMPTY_PAGE;
    throw e;
  }
}

export default function MyDealerPageScreen() {
  const { user, loading } = useRequireAuth();
  const [data, setData] = useState<MyDealerPage | null>(null);
  const [error, setError] = useState<unknown>(null);
  const isDealer = user?.is_verified_dealer === true;

  const load = useCallback(() => {
    loadPage().then(page => { setData(page); setError(null); }).catch(setError);
  }, []);

  useEffect(() => {
    if (isDealer) load();
  }, [isDealer, load]);

  if (loading || !user) return <LoadingState />;

  return (
    <div className="mx-auto max-w-2xl">
      <CabinetBackLink />
      <h1 className="mb-4 text-2xl font-medium text-foreground">{DEALER_PAGE_LABEL}</h1>
      {!isDealer ? (
        <EmptyState title="Сторінка доступна перевіреним дилерам" hint="Подайте заявку на статус дилера."
          action={{ label: 'До кабінету', href: '/me' }} />
      ) : error ? <ErrorState error={error} onRetry={load} />
        : data ? <DealerPageForm initial={data} />
        : <LoadingState />}
    </div>
  );
}
