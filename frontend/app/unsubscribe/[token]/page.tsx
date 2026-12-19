'use client';
import { useEffect, useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { unsubscribeByToken } from '@/api/notifications';
import type { UnsubscribeState } from '@/lib/types';
import LoadingState from '@/components/ui/LoadingState';
import { Button } from '@/components/shadcn/button';

type Phase = 'loading' | 'done' | 'invalid';

/**
 * Відписка одним посиланням (4.9): сторінка сама робить POST один раз, вхід не потрібен.
 * GET листа стан не змінює (сканери пошти), тому дію виконує саме ця сторінка в браузері.
 */
export default function UnsubscribePage() {
  const params = useParams<{ token: string }>();
  // Токен читаємо один раз і прибираємо з адреси: не лишається в історії та аналітиці.
  // useParams віддає сегмент закодованим (`:` → `%3A`); API-клієнт кодує сам, тому тут декодуємо.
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
  // Рівно один POST: у StrictMode (dev) ефект запускається двічі.
  const sent = useRef(false);

  useEffect(() => {
    window.history.replaceState(null, '', '/unsubscribe');
    if (sent.current) return;
    sent.current = true;
    unsubscribeByToken(token)
      .then((result) => {
        setState(result);
        setPhase('done');
      })
      .catch(() => setPhase('invalid'));
  }, [token]);

  const resubscribe = async () => {
    setBusy(true);
    setFailed(false);
    try {
      setState(await unsubscribeByToken(token, 'resubscribe'));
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
            {state.unsubscribed && (
              <Button type="button" variant="outline" onClick={resubscribe} disabled={busy}>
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
