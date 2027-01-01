'use client';
import { useEffect, useId, useRef, useState } from 'react';
import { LoginError, useAuth } from '@/lib/auth-context';
import Captcha from '@/components/ui/Captcha';
import { useAuthConfig, useCaptchaState } from '@/lib/captcha';
import { safeNext } from '@/lib/safe-next';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { Button } from '@/components/shadcn/button';
import PasswordInput from '@/components/forms/PasswordInput';
import { keepFieldFocus } from '@/lib/form-errors';
import { useFieldValidation } from '@/lib/field-validity';
import LoginReasonNotice from '@/components/ui/LoginReasonNotice';
import { hasSocialSignIn, SocialSignInButtons } from '@/components/auth/SocialSignInButtons';
import { signInErrorText } from '@/lib/social-login';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';
import type { SignInHint } from '@/lib/sign-in-hint.server';
import { useTypedBeforeLoad } from '@/lib/use-typed-before-load';
import { clearListingDrafts } from '@/lib/consent';

// Login refused via SSO: the backend redirects to /login?sso_error=<code> without details
// (users/oidc_views.py).
const SSO_ERRORS: Record<string, string> = {
  no_account: 'Акаунта з цим email ще немає. Спочатку зареєструйтеся з цим email, потім входьте через SSO.',
  not_allowed: 'Вхід через SSO для цього акаунта недоступний. Увійдіть паролем або зверніться до підтримки.',
  cancelled: 'Вхід через SSO скасовано.',
  throttled: TOO_MANY_ATTEMPTS,
  failed: 'Не вдалося увійти через SSO. Спробуйте ще раз.',
};

interface Props {
  /** Raw query parameters: the server page reads them, so the form is in the first HTML. */
  query: { next: string | null; ssoError: string | null; authError: string | null; provider: string | null; deletion: string | null };
  hint: SignInHint | null;
}

export default function LoginForm({ query, hint }: Props) {
  const { login, user, loading: checkingSession } = useAuth();
  const emailId = useId();
  const passwordId = useId();
  const router = useRouter();
  // Return only to a path of this site (08-S7, 10-S7).
  const next = safeNext(query.next);
  const ssoErrorCode = query.ssoError;
  const ssoError = ssoErrorCode ? (SSO_ERRORS[ssoErrorCode] ?? SSO_ERRORS.failed) : '';
  const socialError = signInErrorText(query.authError, query.provider);
  // 9.94: the account was deleted by a confirmation in Telegram, which ends here instead of the cabinet.
  const deletionScheduled = query.deletion === 'scheduled';
  // The drafts go as after the usual deletion; only for a guest, so a link cannot erase a signed-in person's.
  useEffect(() => {
    if (deletionScheduled && !checkingSession && !user) clearListingDrafts();
  }, [deletionScheduled, checkingSession, user]);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const fv = useFieldValidation();
  const { config, error: configError, retry: retryConfig } = useAuthConfig();
  const signIn = config ?? hint;
  const ssoOn = Boolean(signIn?.oidc_enabled && signIn.oidc_start_url);
  const formRef = useRef<HTMLFormElement>(null);
  useTypedBeforeLoad(formRef, typed => { setEmail(typed.email ?? ''); setPassword(typed.password ?? ''); });
  const captcha = useCaptchaState();
  // Captcha: right away with CAPTCHA_ON_LOGIN, otherwise after the server response captcha_required.
  const [captchaRequired, setCaptchaRequired] = useState(false);
  // Settings that did not load do not hide a check the server has asked for.
  const captchaSettings = config?.captcha ?? hint?.captcha;
  const showCaptcha = captchaSettings
    ? (captchaSettings.on_login || captchaRequired) && captchaSettings.provider !== 'off'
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
        {deletionScheduled && (
          <p role="status" className="mb-4 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2 text-sm text-foreground">
            Видалення акаунта заплановано. До дати видалення можна увійти через Telegram і скасувати його.
          </p>
        )}
        {ssoError && <p role="alert" className="mb-4 text-destructive text-sm">{ssoError}</p>}
        {socialError && <p role="alert" className="mb-4 text-destructive text-sm">{socialError}</p>}
        {/* Plain link, not fetch: redirects to Keycloak and back (task SSO-1). */}
        {ssoOn && (
          <a href={`${signIn!.oidc_start_url}?${new URLSearchParams({ next })}`}
            data-testid="login-sso"
            className="flex min-h-11 w-full items-center justify-center rounded-xl bg-primary font-medium text-primary-foreground transition-colors hover:bg-primary/90 motion-safe:active:scale-[0.98]">
            Увійти через SSO
          </a>
        )}
        {ssoOn && hasSocialSignIn(signIn) && <div className="h-3" />}
        <SocialSignInButtons config={signIn} next={next} />
        {(ssoOn || hasSocialSignIn(signIn)) && (
          <p className="my-4 flex items-center gap-3 text-xs text-muted-foreground before:h-px before:flex-1 before:bg-border after:h-px after:flex-1 after:bg-border">або email і пароль</p>
        )}
        <form method="post" ref={formRef} onSubmit={submit} className="space-y-4">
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
            <PasswordInput id={passwordId} name="password" autoComplete="current-password" required className="w-full border border-input rounded-lg px-3 py-2 text-base"
              value={password} onChange={e => setPassword(e.target.value)} />
          </div>
          {showCaptcha && (
            <Captcha config={config?.captcha ?? null} expected={hint?.captcha.provider} onToken={captcha.setToken}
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
