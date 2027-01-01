'use client';
import { useEffect, useId, useState } from 'react';
import Link from 'next/link';
import { ApiError, apiGet, apiPost } from '@/api/client';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Label } from '@/components/shadcn/label';
import Captcha from '@/components/ui/Captcha';
import { ConsentFields } from '@/components/forms/ConsentFields';
import { trackEvent } from '@/lib/analytics';
import { getAttribution } from '@/lib/attribution';
import { apiErrorText, useAuthConfig, useCaptchaState } from '@/lib/captcha';
import { safeNext } from '@/lib/safe-next';
import { PROVIDER_NAMES, type SocialProvider } from '@/lib/social-login';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

/**
 * 9.68, 9.94: the provider has confirmed the person; the account is created only after the consents here.
 * Google gives an email, Telegram does not.
 */
export default function SocialSignupForm({ provider }: { provider: SocialProvider }) {
  const path = `/api/v1/auth/external/${provider}/signup/`;
  const name = PROVIDER_NAMES[provider];
  const { config, error: configError, retry: retryConfig } = useAuthConfig();
  const captcha = useCaptchaState();
  const id = useId();
  // null until the server says whom the provider has confirmed.
  const [signup, setSignup] = useState<{ email: string | null } | null>(null);
  const [firstName, setFirstName] = useState('');
  const [agreed, setAgreed] = useState(false);
  const [isAdult, setIsAdult] = useState(false);
  const [error, setError] = useState('');
  const [unavailable, setUnavailable] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    apiGet<{ email: string | null; first_name: string }>(path)
      .then(data => { setSignup({ email: data.email }); setFirstName(data.first_name); })
      .catch(err => setUnavailable(apiErrorText(
        err, `Час на реєстрацію минув. Почніть ще раз кнопкою «Увійти через ${name}».`)));
  }, [path, name]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true); setError('');
    try {
      const attribution = getAttribution();
      const { next } = await apiPost<{ next: string }>(path, {
        first_name: firstName, agreed_to_terms: agreed, confirmed_age_18: isAdult, ...captcha.payload(),
        ...(Object.keys(attribution).length ? { attribution } : {}),
      });
      trackEvent('sign_up', { source: 'register' });
      // A full load: the session cookies are new, the whole app must read them.
      window.location.assign(safeNext(next));
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setError(TOO_MANY_ATTEMPTS);
      else setError(apiErrorText(err, 'Не вдалося зареєструватися. Спробуйте ще раз.'));
      setSaving(false);
      captcha.bump(); // the token works once
    }
  };

  return (
    <div className="max-w-md mx-auto mt-10">
      <div className="bg-card border border-border rounded-2xl p-8 shadow-sm">
        <h1 className="text-2xl font-medium text-foreground mb-6">Реєстрація через {name}</h1>
        {unavailable && <p role="alert" className="text-destructive text-sm">{unavailable}</p>}
        {signup && (
          <form method="post" onSubmit={submit} className="space-y-4">
            <div>
              <Label htmlFor={`${id}-name`} className="mb-1">Ім&apos;я</Label>
              <Input id={`${id}-name`} autoComplete="given-name" maxLength={150} value={firstName}
                onChange={e => setFirstName(e.target.value)} />
            </div>
            {signup.email ? (
              <div>
                <Label htmlFor={`${id}-email`} className="mb-1">Email</Label>
                <Input id={`${id}-email`} type="email" readOnly value={signup.email} />
              </div>
            ) : (
              <p className="rounded-lg border border-border bg-muted px-3 py-2 text-sm text-foreground">
                Акаунт буде без email: якщо втратите Telegram, відновити доступ не вдасться. Email можна додати
                пізніше в кабінеті, розділ «Безпека». Уже маєте акаунт? Не створюйте новий: увійдіть у нього
                й підключіть {name} у «Безпеці».
              </p>
            )}
            <ConsentFields terms={agreed} adult={isAdult} onTerms={setAgreed} onAdult={setIsAdult} />
            <Captcha config={config?.captcha ?? null} onToken={captcha.setToken}
              resetKey={captcha.resetKey} onHoneypot={captcha.setWebsite} configFailed={configError} onRetryConfig={retryConfig} />
            {error && <p role="alert" className="text-destructive text-sm">{error}</p>}
            <Button type="submit" disabled={saving || !captcha.ready} className="w-full min-h-11 rounded-xl">
              {saving ? 'Реєстрація...' : 'Зареєструватися'}
            </Button>
          </form>
        )}
        <p className="mt-4 text-sm text-center text-muted-foreground">
          <Link href="/login" className="text-link underline">До входу</Link>
        </p>
      </div>
    </div>
  );
}
