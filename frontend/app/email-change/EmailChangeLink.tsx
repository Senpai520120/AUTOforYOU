'use client';
import { Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { ApiError, apiPost } from '@/api/client';
import { Button } from '@/components/shadcn/button';
import { useAuth } from '@/lib/auth-context';
import { apiErrorText } from '@/lib/captcha';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

interface Props {
  action: 'confirm' | 'cancel' | 'undo';
  title: string;
  text: string;
  button: string;
  done: string;
}

/** A link from a letter. The change happens only after a click: mail scanners open links by themselves. */
export function EmailChangeLink(props: Props) {
  // useSearchParams without Suspense breaks the page prerender during build.
  return (
    <Suspense fallback={null}>
      <LinkForm {...props} />
    </Suspense>
  );
}

function LinkForm({ action, title, text, button, done }: Props) {
  const params = useSearchParams();
  // The token is read once and removed from the address: it stays out of history, Referer and analytics.
  const [token] = useState(() => params.get('token'));
  useEffect(() => {
    window.history.replaceState(null, '', `/email-change/${action}`);
  }, [action]);
  const { user, refreshUser } = useAuth();
  const [finished, setFinished] = useState(false);
  // Back to a previous address: the old password no longer works, so the next step is the reset.
  const [passwordReset, setPasswordReset] = useState(action === 'undo');
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);

  const submit = async () => {
    setSending(true); setError('');
    try {
      const result = await apiPost<{ password_reset_required?: boolean }>(
        `/api/v1/auth/email-change/${action}/`, { token });
      if (result?.password_reset_required) setPasswordReset(true);
      setFinished(true);
      // The change ends all sessions except this one: the profile shows whether the sign-in remains.
      if (user) await refreshUser();
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setError(TOO_MANY_ATTEMPTS);
      else setError(apiErrorText(err, 'Не вдалося виконати дію. Спробуйте пізніше.'));
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="max-w-md mx-auto mt-10">
      <div className="bg-card border border-border rounded-2xl p-8 shadow-sm text-center">
        <h1 className="text-2xl font-medium text-foreground mb-3">{title}</h1>
        {!token ? (
          <p role="alert" className="text-muted-foreground text-sm">Посилання недійсне або термін його дії минув.</p>
        ) : finished ? (
          <>
            <p role="status" className="text-foreground text-sm mb-4">
              {done}{passwordReset && action === 'confirm' && ' Старий пароль більше не діє: задайте новий.'}
            </p>
            {passwordReset ? (
              <Link href="/password-reset" className="text-link hover:underline">Задати новий пароль</Link>
            ) : (
              <Link href={user ? '/me/security' : '/login'} className="text-link hover:underline">
                {user ? 'До налаштувань безпеки' : 'Увійти'}
              </Link>
            )}
          </>
        ) : (
          <>
            <p className="text-muted-foreground text-sm mb-4">{text}</p>
            {error && <p role="alert" className="text-destructive text-sm mb-3">{error}</p>}
            <Button type="button" onClick={submit} disabled={sending}>{button}</Button>
          </>
        )}
      </div>
    </div>
  );
}
