'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { ApiError } from '@/api/client';
import { getUnsubscribeState, unsubscribeByToken } from '@/api/notifications';
import type { UnsubscribeState } from '@/lib/types';
import LoadingState from '@/components/ui/LoadingState';
import { Button } from '@/components/shadcn/button';

type Phase = 'loading' | 'confirm' | 'done' | 'invalid' | 'failed';

/**
 * One-link unsubscribe (4.9): the page itself makes a POST once, no login is needed.
 * A GET of the email does not change the state (mail scanners), so the action is performed by this page in
 * the browser.
 * Saved-search emails (11.10) wait for a button: a scanner with scripts could also open the page.
 */
export default function UnsubscribePage() {
  const params = useParams<{ token: string }>();
  // The token is read once and removed from the address: it does not stay in history and analytics.
  // useParams returns the segment encoded (`:` → `%3A`); the API client encodes it itself, so it is decoded
  // here.
  const [token] = useState(() => {
    try {
      return decodeURIComponent(params.token);
    } catch {
      return params.token;
    }
  });
  const [phase, setPhase] = useState<Phase>('loading');
  const [state, setState] = useState<UnsubscribeState | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  // Exactly one run: in StrictMode (dev) the effect runs twice.
  const sent = useRef(false);

  const open = useCallback(async () => {
    setPhase('loading');
    try {
      const link = await getUnsubscribeState(token);
      const ask = link.kind === 'saved_search' && !link.unsubscribed;
      setState(ask || link.unsubscribed ? link : await unsubscribeByToken(token));
      setPhase(ask ? 'confirm' : 'done');
    } catch (e) {
      // Only an answer about the link itself means a bad link: after a failure the same link still works.
      setPhase(e instanceof ApiError && [400, 404].includes(e.status) ? 'invalid' : 'failed');
    }
  }, [token]);

  useEffect(() => {
    window.history.replaceState(null, '', '/unsubscribe');
    if (sent.current) return;
    sent.current = true;
    void open();
  }, [open]);

  const change = async (action: 'unsubscribe' | 'resubscribe') => {
    setBusy(true);
    setFailed(false);
    try {
      setState(await unsubscribeByToken(token, action));
      setPhase('done');
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="max-w-md mx-auto mt-10">
      <div className="bg-card border border-border rounded-2xl p-8 shadow-sm text-center">
        {phase === 'loading' && <LoadingState />}
        {phase === 'invalid' && (
          <>
            <h1 className="text-2xl font-medium text-foreground mb-3">Посилання недійсне або застаріле</h1>
            <p className="text-muted-foreground text-sm mb-4">
              Підписку не змінено. Керувати сповіщеннями можна в кабінеті.
            </p>
            <Link href="/me/notifications" className="text-link hover:underline">До кабінету</Link>
          </>
        )}
        {phase === 'failed' && (
          <>
            <h1 className="text-2xl font-medium text-foreground mb-3">Не вдалося відписатися</h1>
            <p className="text-muted-foreground text-sm mb-4">Зараз не вийшло. Посилання ще дійсне: спробуйте трохи пізніше.</p>
            <Button type="button" onClick={() => void open()}>Спробувати ще раз</Button>
          </>
        )}
        {phase === 'confirm' && state && (
          <>
            <h1 className="text-2xl font-medium text-foreground mb-3">Відписатися від листів?</h1>
            <p className="text-muted-foreground text-sm mb-4">
              Листи про {state.topic} більше не надходитимуть. Сам пошук і сповіщення на сайті залишаться.
            </p>
            <Button type="button" onClick={() => change('unsubscribe')} disabled={busy}>
              Відписатися
            </Button>
            {failed && (
              <p role="alert" className="mt-3 text-sm text-destructive">Не вдалося відписатися. Спробуйте ще раз.</p>
            )}
          </>
        )}
        {phase === 'done' && state && (
          <>
            <h1 className="text-2xl font-medium text-foreground mb-3">
              {state.unsubscribed
                ? `Ви відписалися від листів про ${state.topic}`
                : `Підписку на листи про ${state.topic} повернено`}
            </h1>
            <p className="text-muted-foreground text-sm mb-4">
              {state.unsubscribed
                ? 'Такі листи більше не надходитимуть. Службові листи (підтвердження пошти, пароль) ви все одно отримаєте.'
                : 'Ми знову надсилатимемо такі листи.'}
            </p>
            {state.unsubscribed && state.kind === 'saved_search' && (
              <p className="text-sm">
                Увімкнути листи знову можна в{' '}
                <Link href="/me/saved-searches" className="text-link hover:underline">кабінеті</Link>.
              </p>
            )}
            {state.unsubscribed && state.kind !== 'saved_search' && (
              <Button type="button" variant="outline" onClick={() => change('resubscribe')} disabled={busy}>
                Повернути підписку
              </Button>
            )}
            {failed && (
              <p role="alert" className="mt-3 text-sm text-destructive">Не вдалося повернути підписку. Спробуйте ще раз.</p>
            )}
          </>
        )}
      </div>
    </div>
  );
}
