'use client';
import { useCallback, useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { useAuth } from '@/lib/auth-context';

/**
 * Runs an action that needs an account; a guest goes to /login.
 *
 * Until the profile has loaded we do not know who clicked, so the click waits for it. Without this a signed-in
 * user who clicks early is taken for a guest and sent to the login page.
 *
 * `returnHere`: the guest comes back to the current page, query included, after signing in.
 */
export function useSignedInAction({ returnHere = false } = {}) {
  const { user, loading } = useAuth();
  const router = useRouter();
  const waiting = useRef<(() => void) | null>(null);

  const run = useCallback((action: () => void) => {
    if (loading) waiting.current = action;
    else if (user) action();
    else if (returnHere) {
      const here = `${window.location.pathname}${window.location.search}`;
      router.push(`/login?next=${encodeURIComponent(here)}`);
    } else router.push('/login');
  }, [user, loading, router, returnHere]);

  useEffect(() => {
    if (loading || !waiting.current) return;
    const action = waiting.current;
    waiting.current = null;
    run(action);
  }, [loading, run]);

  return run;
}
