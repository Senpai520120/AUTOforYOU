'use client';
/** «Другий шанс» (10.14): a link to a calculation without personal data, and «надіслати собі» by email. */
import { useEffect, useState } from 'react';
import { leadsApi } from '@/api/leads';
import { ApiError } from '@/api/client';
import { apiErrorText, useAuthConfig, useCaptchaState } from '@/lib/captcha';
import type { CalcResult } from '@/lib/types';
import Captcha from '@/components/ui/Captcha';
import PrintButton from '@/components/calculator/PrintButton';
import ShareLink from '@/components/calculator/ShareLink';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Label } from '@/components/shadcn/label';
import { Mail } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

function SendForm({ result }: { result: CalcResult }) {
  const { config, error: configError, retry: retryConfig } = useAuthConfig();
  const captcha = useCaptchaState();
  const [email, setEmail] = useState('');
  const [sending, setSending] = useState(false);
  const [sentTo, setSentTo] = useState('');
  const [error, setError] = useState('');

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSending(true);
    setError('');
    setSentTo('');
    try {
      await leadsApi.sendCalculation({
        email: email.trim(),
        calculation_id: result.calculation_id,
        calculation_token: result.calculation_token,
        ...captcha.payload(),
      });
      setSentTo(email.trim());
    } catch (err) {
      setError(err instanceof ApiError && err.status === 429
        ? 'Забагато листів, спробуйте пізніше.'
        : apiErrorText(err, 'Не вдалося надіслати лист.'));
    } finally {
      setSending(false);
      captcha.bump();
    }
  };

  return (
    <form method="post" onSubmit={submit} className="mt-3 space-y-3" data-testid="send-calculation-form">
      <div>
        <Label htmlFor="send-calculation-email" className="mb-1.5">Email, куди надіслати</Label>
        <Input id="send-calculation-email" type="email" inputMode="email" autoComplete="email" required maxLength={254}
          value={email} onChange={(e) => setEmail(e.target.value)} />
      </div>
      <Captcha config={config?.captcha ?? null} onToken={captcha.setToken} resetKey={captcha.resetKey}
        onHoneypot={captcha.setWebsite} configFailed={configError} onRetryConfig={retryConfig} />
      <Button type="submit" variant="outline" disabled={sending || !captcha.ready}>
        {sending ? 'Надсилаю...' : 'Надіслати лист'}
      </Button>
      {sentTo && <p role="status" className="text-sm text-foreground">Лист із розрахунком надіслано на {sentTo}.</p>}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </form>
  );
}

export default function ShareCalculation({ result, onLinkChange }: {
  result: CalcResult;
  onLinkChange: (url: string | null) => void;
}) {
  const [emailAvailable, setEmailAvailable] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    let alive = true;
    leadsApi.emailOptions()
      .then((o) => { if (alive) setEmailAvailable(o.email_available); })
      .catch(() => { /* without a reply there is no email button */ });
    return () => { alive = false; };
  }, []);

  return (
    <div className="mt-4 print:hidden" data-testid="share-calculation">
      <ShareLink calculationId={result.calculation_id} calculationToken={result.calculation_token}
        onLinkChange={onLinkChange}>
        <PrintButton />
        {emailAvailable && (
          <Button type="button" variant="outline" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
            <Mail strokeWidth={ICON_STROKE} aria-hidden="true" />
            Надіслати собі на email
          </Button>
        )}
      </ShareLink>
      {open && <SendForm result={result} />}
    </div>
  );
}
