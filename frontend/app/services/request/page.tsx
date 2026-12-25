'use client';
import { Suspense, useEffect, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { localApi } from '@/api/local';
import OpenRequestForm from '@/components/services/OpenRequestForm';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import LoadingState from '@/components/ui/LoadingState';
import { HOME_LABEL, SERVICES_LABEL } from '@/lib/labels';
import type { LocalListing } from '@/lib/types';
import { useRequireAuth } from '@/lib/use-require-auth';

/** `?listing=` comes from the button of an ad. An ad that is gone leaves the usual empty form. */
function RequestFor({ listingId }: { listingId: number }) {
  const [car, setCar] = useState<LocalListing | null>();
  useEffect(() => {
    let alive = true;
    localApi.detail(listingId)
      .then(ad => { if (alive) setCar(ad.status === 'active' ? ad : null); })
      .catch(() => { if (alive) setCar(null); });
    return () => { alive = false; };
  }, [listingId]);
  if (car === undefined) return <LoadingState />;
  return (
    <>
      {car && (
        <p className="mb-4 text-sm text-foreground" data-testid="request-car">
          Перевірка авто з оголошення:{' '}
          <Link href={`/local/${car.id}`} className="text-link underline underline-offset-4">
            {car.make} {car.model}, {car.year}
          </Link>
        </p>
      )}
      <OpenRequestForm car={car ?? undefined} />
    </>
  );
}

function RequestScreen() {
  const { user, loading } = useRequireAuth();
  const listing = useSearchParams().get('listing') ?? '';
  if (loading || !user) return <LoadingState />;
  return (
    <div className="mx-auto max-w-2xl">
      <Breadcrumbs crumbs={[
        { name: HOME_LABEL, path: '/' }, { name: SERVICES_LABEL, path: '/services' }, { name: 'Заявка для всіх майстрів', path: '/services/request' },
      ]} />
      <h1 className="mb-2 mt-4 text-2xl font-medium text-foreground">Заявка для всіх майстрів</h1>
      <p className="mb-4 text-sm text-muted-foreground">
        Майстри запропонують свою ціну, ви оберете одного.
      </p>
      {/^\d{1,10}$/.test(listing) ? <RequestFor listingId={Number(listing)} /> : <OpenRequestForm />}
    </div>
  );
}

export default function OpenRequestPage() {
  return <Suspense fallback={<LoadingState />}><RequestScreen /></Suspense>;
}
