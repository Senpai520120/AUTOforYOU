'use client';
import { Suspense, useEffect, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { ApiError, apiPost } from '@/api/client';
import { apiErrorText } from '@/lib/captcha';
import { Button } from '@/components/shadcn/button';
import PasswordInput from '@/components/forms/PasswordInput';
import { PasswordRequirements } from '@/components/forms/PasswordRequirements';
import { keepFieldFocus } from '@/lib/form-errors';
import { PASSWORD_MIN_LENGTH, useFieldValidation } from '@/lib/field-validity';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

export default function PasswordResetConfirmPage() {
  // useSearchParams without Suspense breaks the page prerender during build.
  return (
    <Suspense fallback={null}>
      <ConfirmForm />
    </Suspense>
  );
}

function ConfirmForm() {
  const params = useSearchParams();
  // uid/token are read once and removed from the address: the token does not stay in history and Referer.
  const [{ uid, token }] = useState(() => ({ uid: params.get('uid'), token: params.get('token') }));
  useEffect(() => {
    window.history.replaceState(null, '', '/password-reset/confirm');
  }, []);
  const [password, setPassword] = useState('');
  const [password2, setPassword2] = useState('');
  const [error, setError] = useState('');
  const [done, setDone] = useState(false);
  const [telegramUnlinked, setTelegramUnlinked] = useState(false);
  const [loading, setLoading] = useState(false);
  const v = useFieldValidation();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true); setError('');
    try {
      const { telegram_unlinked } = await apiPost<{ telegram_unlinked: boolean }>(
        '/api/v1/auth/password-reset/confirm/', { uid, token, new_password: password, new_password2: password2 },
      );
      setTelegramUnlinked(telegram_unlinked);
      setDone(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setError(TOO_MANY_ATTEMPTS);
      else setError(apiErrorText(err, 'Не вдалося змінити пароль. Спробуйте пізніше.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="max-w-md mx-auto mt-10">
      <div className="bg-card border border-border rounded-2xl p-8 shadow-sm">
        <h1 className="text-2xl font-medium text-foreground mb-6">Новий пароль</h1>
        {!uid || !token ? (
          <div role="alert">
            <p className="text-foreground text-sm mb-4">Посилання недійсне або термін його дії минув.</p>
            <Link href="/password-reset" className="text-link hover:underline text-sm">Запросити нове посилання</Link>
          </div>
        ) : done ? (
          <div role="status" data-testid="reset-done">
            <p className="text-foreground text-sm mb-4">Пароль змінено. Усі пристрої вийшли з акаунту — увійдіть із новим паролем.</p>
            {telegramUnlinked && (
              <p className="text-foreground text-sm mb-4">
                Telegram відв’язано від акаунту. Після входу підключіть його знову в кабінеті, щоб отримувати сповіщення
                й підтвердити номер телефону.
              </p>
            )}
            <Link href="/login" className="text-link hover:underline text-sm">Увійти</Link>
          </div>
        ) : (
          <form method="post" onSubmit={submit} className="space-y-4">
            <div>
              <label htmlFor="new-password" className="block text-sm font-medium text-foreground mb-1">Новий пароль</label>
              <PasswordInput id="new-password" name="password" required autoComplete="new-password"
                minLength={PASSWORD_MIN_LENGTH} aria-describedby="new-password-rules"
                aria-invalid={v.errors.password ? true : undefined}
                className="w-full border border-input rounded-lg px-3 py-2 aria-[invalid=true]:border-destructive"
                value={password} onBlur={v.onBlur}
                onChange={(e) => { setPassword(e.target.value); v.recheck(e.currentTarget); }} />
              {v.errors.password && <p data-testid="password-error" className="mt-1 text-sm text-destructive">{v.errors.password}</p>}
              <div className="mt-2">
                <PasswordRequirements id="new-password-rules" password={password} password2={password2} />
              </div>
            </div>
            <div>
              <label htmlFor="new-password2" className="block text-sm font-medium text-foreground mb-1">Повторіть пароль</label>
              <PasswordInput id="new-password2" required autoComplete="new-password"
                className="w-full border border-input rounded-lg px-3 py-2"
                value={password2} onChange={(e) => setPassword2(e.target.value)} />
            </div>
            {error && (
              <div role="alert" data-testid="form-error" className="text-destructive text-sm">
                <p>{error}</p>
                <Link href="/password-reset" className="text-link hover:underline">Запросити нове посилання</Link>
              </div>
            )}
            <Button type="submit" onMouseDown={keepFieldFocus} disabled={loading} className="w-full rounded-xl">
              {loading ? 'Зберігаємо...' : 'Змінити пароль'}
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}
