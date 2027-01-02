'use client';
import { useCallback, useEffect, useState } from 'react';
import { CircleAlert } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { useAutoRetry } from '@/lib/auto-retry';
import { useAuth } from '@/lib/auth-context';
import { ICON_STROKE } from '@/lib/utils';

/** The sign-in check failed for a moment: says so in place of a redirect to /login and offers a retry. */
export default function SessionCheckNotice() {
  const { checkFailed, retryAfterMs, refreshUser } = useAuth();
  const [checking, setChecking] = useState(false);

  const retry = useCallback(async () => {
    setChecking(true);
    await refreshUser();
    setChecking(false);
  }, [refreshUser]);

  useEffect(() => {
    if (!checkFailed) return;
    window.addEventListener('online', retry);
    return () => window.removeEventListener('online', retry);
  }, [checkFailed, retry]);

  useAutoRetry(checkFailed, refreshUser, retryAfterMs);

  if (!checkFailed) return null;
  return (
    <div role="alert" className="mb-6 rounded-xl border border-destructive/40 bg-destructive/5 p-4 text-sm">
      <p className="flex items-start gap-2">
        <CircleAlert className="mt-0.5 size-5 shrink-0 text-destructive" strokeWidth={ICON_STROKE} aria-hidden="true" />
        Не вдалося завантажити ваш профіль. Ви не вийшли з акаунта: зачекайте трохи і спробуйте ще раз.
      </p>
      <Button type="button" variant="outline" onClick={retry} disabled={checking} className="mt-3">
        {checking ? 'Перевіряємо…' : 'Спробувати ще раз'}
      </Button>
    </div>
  );
}
