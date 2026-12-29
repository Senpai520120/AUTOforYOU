'use client';
import { Suspense, useId, useState } from 'react';
import { LoginError, useAuth } from '@/lib/auth-context';
import Captcha from '@/components/ui/Captcha';
import { useAuthConfig, useCaptchaState } from '@/lib/captcha';
import { safeNext } from '@/lib/safe-next';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { Button } from '@/components/shadcn/button';
import PasswordInput from '@/components/forms/PasswordInput';
import { keepFieldFocus } from '@/lib/form-errors';
import { useFieldValidation } from '@/lib/field-validity';
import LoginReasonNotice from '@/components/ui/LoginReasonNotice';
import { hasSocialSignIn, SocialSignInButtons } from '@/components/auth/SocialSignInButtons';
import { signInErrorText } from '@/lib/social-login';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

export default function LoginPage() {
  // useSearchParams without Suspense breaks the page prerender during build.
  return (
    <Suspense fallback={null}>
      <LoginForm />
    </Suspense>
  );
}

// Login refused via SSO: the backend redirects to /login?sso_error=<code> without details
// (users/oidc_views.py).
const SSO_ERRORS: Record<string, string> = {
  no_account: 'Акаунта з цим email ще немає. Спочатку зареєструйтеся з цим email, потім входьте через SSO.',
  not_allowed: 'Вхід через SSO для цього акаунта недоступний. Увійдіть паролем або зверніться до підтримки.',
  cancelled: 'Вхід через SSO скасовано.',
  throttled: TOO_MANY_ATTEMPTS,
  failed: 'Не вдалося увійти через SSO. Спробуйте ще раз.',
};

function LoginForm() {
  const { login } = useAuth();
  const emailId = useId();
  const passwordId = useId();
  const router = useRouter();
  const params = useSearchParams();
  // Return only to a path of this site (08-S7, 10-S7).
  const next = safeNext(params.get('next'));
  const ssoErrorCode = params.get('sso_error');
  const ssoError = ssoErrorCode ? (SSO_ERRORS[ssoErrorCode] ?? SSO_ERRORS.failed) : '';
  const socialError = signInErrorText(params.get('auth_error'), params.get('provider'));
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const fv = useFieldValidation();
  const { config, error: configError, retry: retryConfig } = useAuthConfig();
  const ssoOn = Boolean(config?.oidc_enabled && config.oidc_start_url);
  const captcha = useCaptchaState();
  // Captcha: right away with CAPTCHA_ON_LOGIN, otherwise after the server response captcha_required.
  const [captchaRequired, setCaptchaRequired] = useState(false);
  // Settings that did not load do not hide a check the server has asked for.
  const showCaptcha = config
    ? (config.captcha.on_login || captchaRequired) && config.captcha.provider !== 'off'
    : captchaRequired;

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
      if (showCaptcha || captchaRequired) captcha.bump(); // token is one-time
    }
  };

  return (
    // 10.36 item 22: no card frame, no welcome text; SSO is the main way when it is on.
    <div className="max-w-sm mx-auto mt-6 sm:mt-10" data-testid="login-screen">
      <div>
        <h1 className="text-2xl font-medium text-foreground mb-6">Вхід</h1>
        <LoginReasonNotice next={next} />
        {ssoError && <p role="alert" className="mb-4 text-destructive text-sm">{ssoError}</p>}
        {socialError && <p role="alert" className="mb-4 text-destructive text-sm">{socialError}</p>}
        {/* Plain link, not fetch: redirects to Keycloak and back (task SSO-1). */}
        {ssoOn && (
          <a href={`${config!.oidc_start_url}?${new URLSearchParams({ next })}`}
            data-testid="login-sso"
            className="flex min-h-11 w-full items-center justify-center rounded-xl bg-primary font-medium text-primary-foreground transition-colors hover:bg-primary/90 motion-safe:active:scale-[0.98]">
            Увійти через SSO
          </a>
        )}
        {ssoOn && hasSocialSignIn(config) && <div className="h-3" />}
        <SocialSignInButtons config={config} next={next} />
        {(ssoOn || hasSocialSignIn(config)) && (
          <p className="my-4 flex items-center gap-3 text-xs text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border">або email і пароль</p>
        )}
        <form method="post" onSubmit={submit} className="space-y-4">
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
            <PasswordInput id={passwordId} autoComplete="current-password" required className="w-full border border-input rounded-lg px-3 py-2 text-base"
              value={password} onChange={e => setPassword(e.target.value)} />
          </div>
          {showCaptcha && (
            <Captcha config={config?.captcha ?? null} onToken={captcha.setToken}
              resetKey={captcha.resetKey} onHoneypot={captcha.setWebsite} configFailed={configError} onRetryConfig={retryConfig} />
          )}
          {error && <p role="alert" className="text-destructive text-sm">{error}</p>}
          <Button type="submit" onMouseDown={keepFieldFocus} variant={ssoOn ? 'outline' : 'default'} disabled={loading || (showCaptcha && !captcha.ready)} className="w-full rounded-xl">
            {loading ? 'Вхід...' : 'Увійти'}
          </Button>
        </form>
        <p className="mt-4 text-sm text-center text-muted-foreground">
          <Link href="/password-reset" className="text-link hover:underline">Забули пароль?</Link>
        </p>
        <p className="mt-2 text-sm text-center text-muted-foreground">
          Немає акаунту? <Link href={next === '/me' ? '/register' : `/register?${new URLSearchParams({ next })}`} className="text-link underline">Реєстрація</Link>
        </p>
        <p className="mt-6 text-xs text-center text-muted-foreground" data-testid="login-legal">
          <Link href="/terms" className="hover:underline">Умови використання</Link>
          {' · '}
          <Link href="/privacy" className="hover:underline">Політика конфіденційності</Link>
        </p>
      </div>
    </div>
  );
}
