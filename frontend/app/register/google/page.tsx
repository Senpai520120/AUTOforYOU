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
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

const PATH = '/api/v1/auth/external/google/signup/';
const EXPIRED = 'Час на реєстрацію минув. Почніть ще раз кнопкою «Увійти через Google».';

/** 9.68: Google has confirmed the address; the account is created only after the consents here. */
export default function GoogleSignupPage() {
  const { config, error: configError, retry: retryConfig } = useAuthConfig();
  const captcha = useCaptchaState();
  const id = useId();
  const [email, setEmail] = useState('');
  const [firstName, setFirstName] = useState('');
  const [agreed, setAgreed] = useState(false);
  const [isAdult, setIsAdult] = useState(false);
  const [error, setError] = useState('');
  const [unavailable, setUnavailable] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    apiGet<{ email: string; first_name: string }>(PATH)
      .then(data => { setEmail(data.email); setFirstName(data.first_name); })
      .catch(err => setUnavailable(apiErrorText(err, EXPIRED)));
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true); setError('');
    try {
      const attribution = getAttribution();
      const { next } = await apiPost<{ next: string }>(PATH, {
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
        <h1 className="text-2xl font-medium text-foreground mb-6">Реєстрація через Google</h1>
        {unavailable && <p role="alert" className="text-destructive text-sm">{unavailable}</p>}
        {email && (
          <form method="post" onSubmit={submit} className="space-y-4">
            <div>
              <Label htmlFor={`${id}-name`} className="mb-1">Ім&apos;я</Label>
              <Input id={`${id}-name`} autoComplete="given-name" maxLength={150} value={firstName}
                onChange={e => setFirstName(e.target.value)} />
            </div>
            <div>
              <Label htmlFor={`${id}-email`} className="mb-1">Email</Label>
              <Input id={`${id}-email`} type="email" readOnly value={email} />
            </div>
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
