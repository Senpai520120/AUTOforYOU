'use client';

import { useEffect } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { useAuth } from './auth-context';

/**
 * Client-side protection of a private page (08-S7): a guest → /login?next=<current path>.
 * The 401 itself redirects nowhere (api/client) — only the pages that call this hook.
 */
export function useRequireAuth() {
  const auth = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const { user, loading } = auth;

  useEffect(() => {
    if (loading || user) return;
    // search is read in an effect (client only): useSearchParams would require Suspense on every private page.
    const next = `${pathname}${window.location.search}`;
    router.replace(`/login?next=${encodeURIComponent(next)}`);
  }, [user, loading, router, pathname]);

  return auth;
}
