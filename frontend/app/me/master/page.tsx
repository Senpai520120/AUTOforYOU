'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { servicesApi } from '@/api/services';
import ProfileWizard from '@/components/services/ProfileWizard';
import ErrorState from '@/components/ui/ErrorState';
import LoadingState from '@/components/ui/LoadingState';
import { ApiError } from '@/lib/errors';
import type { MyProfile, ServiceCategory } from '@/lib/services';
import { useRequireAuth } from '@/lib/use-require-auth';

/** A master without a saved step yet: the server creates the profile on the first save. */
const EMPTY_PROFILE: MyProfile = {
  id: 0, display_name: '', kind: '', phone: '', region: null, city: null, city_name: '', address: '',
  description: '', schedule: '', works_on_site: false, services: [], photos: [],
  works: [],
  missing: ['services', 'city', 'kind', 'display_name', 'phone'], status: 'draft', moderation_comment: '',
  is_verified: false,
  // the first saved step replaces it with the answer of the server
  phone_locked: true,
};

async function loadProfile(): Promise<MyProfile> {
  try {
    return await servicesApi.myProfile();
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return EMPTY_PROFILE;
    throw e;
  }
}

export default function MasterProfilePage() {
  const { user, loading } = useRequireAuth();
  const [data, setData] = useState<{ profile: MyProfile; categories: ServiceCategory[] } | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(() => {
    Promise.all([loadProfile(), servicesApi.categories()])
      .then(([profile, categories]) => { setData({ profile, categories }); setError(null); })
      .catch(setError);
  }, []);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  if (loading || !user) return <LoadingState />;

  return (
    <div className="mx-auto max-w-2xl">
      <div className="mb-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/me" className="hover:text-link">Кабінет</Link>
        <span>/</span>
        <span>Профіль майстра</span>
      </div>
      <h1 className="mb-4 text-xl font-medium text-foreground">Профіль майстра</h1>
      {error ? <ErrorState error={error} onRetry={load} />
        : data ? <ProfileWizard initial={data.profile} categories={data.categories} />
        : <LoadingState />}
    </div>
  );
}
