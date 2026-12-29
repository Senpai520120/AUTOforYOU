'use client';
import { Suspense, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { apiPost } from '@/api/client';
import { useAuth } from '@/lib/auth-context';
import { hasSessionHint } from '@/lib/session-hint';

export default function VerifyEmailPage() {
  // useSearchParams without Suspense breaks the page prerender during build.
  return (
    <Suspense fallback={null}>
      <VerifyEmail />
    </Suspense>
  );
}

function VerifyEmail() {
  const params = useSearchParams();
  // uid/token are read once and removed from the address: the token does not stay in history, Referer and
  // analytics.
  const [{ uid, token }] = useState(() => ({ uid: params.get('uid'), token: params.get('token') }));
  useEffect(() => {
    window.history.replaceState(null, '', '/verify-email');
  }, []);
  const { user, refreshUser } = useAuth();
  const [state, setState] = useState<'loading' | 'ok' | 'error'>(uid && token ? 'loading' : 'error');
  // A one-time link: in StrictMode (dev) the effect runs twice; the second request would give an error.
  const sent = useRef(false);

  useEffect(() => {
    if (!uid || !token || sent.current) return;
    sent.current = true;
    apiPost('/api/v1/auth/verify-email/', { uid, token })
      .then(() => {
        setState('ok');
        // If there is a session, refresh the profile (the banner in /me disappears).
        if (hasSessionHint()) void refreshUser();
      })
      .catch(() => setState('error'));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [uid, token]);

  return (
    <div className="max-w-md mx-auto mt-10">
      <div className="bg-card border border-border rounded-2xl p-8 shadow-sm text-center">
        {state === 'loading' && <p className="text-muted-foreground">Підтверджуємо email…</p>}
        {state === 'ok' && (
          <>
            <h1 className="text-2xl font-medium text-foreground mb-3">Email підтверджено</h1>
            <p className="text-muted-foreground text-sm mb-4">Дякуємо! Тепер вам доступні всі функції сайту.</p>
            <Link href={user ? '/me' : '/login'} className="text-link hover:underline">
              {user ? 'До кабінету' : 'Увійти'}
            </Link>
          </>
        )}
        {state === 'error' && (
          <>
            <h1 className="text-2xl font-medium text-foreground mb-3">Не вдалося підтвердити email</h1>
            <p className="text-muted-foreground text-sm mb-4">
              Посилання недійсне, прострочене або вже використане. Увійдіть і надішліть лист ще раз
              у кабінеті.
            </p>
            <Link href="/login?next=/me" className="text-link hover:underline">Увійти</Link>
          </>
        )}
      </div>
    </div>
  );
}
