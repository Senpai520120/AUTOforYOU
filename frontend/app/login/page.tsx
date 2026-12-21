'use client';
import { Suspense, useId, useState } from 'react';
import { LoginError, useAuth } from '@/lib/auth-context';
import Captcha from '@/components/ui/Captcha';
import { useAuthConfig, useCaptchaState } from '@/lib/captcha';
import { safeNext } from '@/lib/safe-next';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { Button } from '@/components/shadcn/button';
import { useFieldValidation } from '@/lib/field-validity';
import ListingSubmitNotice, { isListingSubmitNext } from '@/components/ui/ListingSubmitNotice';

export default function LoginPage() {
  // useSearchParams без Suspense ламає пререндер сторінки під час build.
  return (
    <Suspense fallback={null}>
      <LoginForm />
    </Suspense>
  );
}

// Відмова входу через SSO: бекенд повертає на /login?sso_error=<код> без подробиць (users/oidc_views.py).
const SSO_ERRORS: Record<string, string> = {
  no_account: 'Акаунта з цим email ще немає. Спочатку зареєструйтеся з цим email, потім входьте через SSO.',
  not_allowed: 'Вхід через SSO для цього акаунта недоступний. Увійдіть паролем або зверніться до підтримки.',
  cancelled: 'Вхід через SSO скасовано.',
  throttled: 'Забагато спроб. Спробуйте пізніше.',
  failed: 'Не вдалося увійти через SSO. Спробуйте ще раз.',
};

function LoginForm() {
  const { login } = useAuth();
  const emailId = useId();
  const passwordId = useId();
  const router = useRouter();
  const params = useSearchParams();
  // Повернення тільки на шлях цього сайту (08-S7, 10-S7).
  const next = safeNext(params.get('next'));
  const ssoErrorCode = params.get('sso_error');
  const ssoError = ssoErrorCode ? (SSO_ERRORS[ssoErrorCode] ?? SSO_ERRORS.failed) : '';
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const fv = useFieldValidation();
  const { config } = useAuthConfig();
  const captcha = useCaptchaState();
  // Капча: одразу при CAPTCHA_ON_LOGIN, інакше після відповіді сервера captcha_required.
  const [captchaRequired, setCaptchaRequired] = useState(false);
  const showCaptcha = !!config && (config.captcha.on_login || captchaRequired) && config.captcha.provider !== 'off';

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true); setError('');
    try {
      await login(email, password, showCaptcha ? captcha.payload() : undefined);
      router.replace(next);
    } catch (err: unknown) {
      if (err instanceof LoginError && err.captchaRequired) setCaptchaRequired(true);
      setError((err as Error).message);
    } finally {
      setLoading(false);
      if (showCaptcha || captchaRequired) captcha.bump(); // токен одноразовий
    }
  };

  return (
    <div className="max-w-md mx-auto mt-10">
      <div className="bg-card border border-border rounded-2xl p-8 shadow-sm">
        <h1 className="text-2xl font-medium text-foreground mb-6">Вхід</h1>
        {isListingSubmitNext(next) && <ListingSubmitNotice />}
        {ssoError && <p role="alert" className="mb-4 text-destructive text-sm">{ssoError}</p>}
        <form onSubmit={submit} className="space-y-4">
          <div>
            <label htmlFor={emailId} className="block text-sm font-medium text-foreground mb-1">Email</label>
            <input id={emailId} name="email" type="email" autoComplete="email" inputMode="email" required
              className="w-full border border-input rounded-lg px-3 py-2 text-base aria-[invalid=true]:border-destructive"
              aria-invalid={fv.errors.email ? true : undefined} aria-describedby={fv.errors.email ? `${emailId}-err` : undefined}
              value={email} onBlur={fv.onBlur} onChange={e => { setEmail(e.target.value); fv.recheck(e.currentTarget); }} />
            {fv.errors.email && <p id={`${emailId}-err`} data-testid="email-error" className="mt-1 text-sm text-destructive">{fv.errors.email}</p>}
          </div>
          <div>
            <label htmlFor={passwordId} className="block text-sm font-medium text-foreground mb-1">Пароль</label>
            <input id={passwordId} type="password" autoComplete="current-password" required className="w-full border border-input rounded-lg px-3 py-2 text-base"
              value={password} onChange={e => setPassword(e.target.value)} />
          </div>
          {showCaptcha && (
            <Captcha config={config?.captcha ?? null} onToken={captcha.setToken}
              resetKey={captcha.resetKey} onHoneypot={captcha.setWebsite} />
          )}
          {error && <p role="alert" className="text-destructive text-sm">{error}</p>}
          <Button type="submit" disabled={loading || (showCaptcha && !captcha.ready)} className="w-full rounded-xl">
            {loading ? 'Вхід...' : 'Увійти'}
          </Button>
        </form>
        {config?.oidc_enabled && config.oidc_start_url && (
          // Звичайне посилання, не fetch: далі редіректи на Keycloak і назад (задача SSO-1).
          <a href={`${config.oidc_start_url}?${new URLSearchParams({ next })}`}
            className="mt-3 block w-full text-center border border-input hover:border-ring text-foreground font-medium py-2.5 rounded-xl transition-colors">
            Увійти через SSO
          </a>
        )}
        <p className="mt-4 text-sm text-center text-muted-foreground">
          <Link href="/password-reset" className="text-link hover:underline">Забули пароль?</Link>
        </p>
        <p className="mt-2 text-sm text-center text-muted-foreground">
          Немає акаунту? <Link href={next === '/me' ? '/register' : `/register?${new URLSearchParams({ next })}`} className="text-link underline">Реєстрація</Link>
        </p>
      </div>
    </div>
  );
}
