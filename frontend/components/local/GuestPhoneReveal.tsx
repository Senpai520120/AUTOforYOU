'use client';
/**
 * The seller's phone for a guest after the captcha (task 4.5a, F3.2/Q2).
 *
 * «Показати телефон» expands the captcha (Turnstile or honeypot from /auth/config/), «Показати номер»
 * sends POST /contact/ with the token. Refusals are shown with the server's text: captcha, daily limit (429),
 * guest display disabled (503), listing unavailable (404). The number appears in the DOM only after a 200.
 * The «expanded» state is controlled from outside (usePhoneReveal, 6.6): the bottom panel opens this same
 * captcha.
 */
import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import Captcha from '@/components/ui/Captcha';
import { localApi } from '@/api/local';
import { useAuthConfig, useCaptchaState } from '@/lib/captcha';
import { NO_PHONE_TEXT, phoneErrorText } from '@/lib/usePhoneReveal';
import { CircleAlert, Phone } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { ICON_STROKE } from '@/lib/utils';

export default function GuestPhoneReveal({ listingId, open, onOpen, onPhone }: {
  listingId: number;
  open: boolean;
  onOpen: () => void;
  onPhone: (phone: string) => void;
}) {
  if (!open) {
    return (
      <Button type="button" size="lg" onClick={onOpen} className="w-full font-medium">
        <Phone strokeWidth={ICON_STROKE} aria-hidden="true" />
        Показати телефон
      </Button>
    );
  }
  return <GuestCaptchaForm listingId={listingId} onPhone={onPhone} />;
}

function GuestCaptchaForm({ listingId, onPhone }: { listingId: number; onPhone: (phone: string) => void }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const { config, error: configError, retry: retryConfig } = useAuthConfig();
  const captcha = useCaptchaState();
  const boxRef = useRef<HTMLDivElement>(null);

  // 10.25: the bottom panel opened the captcha — we scroll to and focus the block (keyboard and screen reader).
  useEffect(() => {
    const el = boxRef.current;
    el?.scrollIntoView({ block: 'center' });
    el?.focus({ preventScroll: true });
  }, []);

  const submit = async () => {
    setLoading(true);
    setError('');
    try {
      const data = await localApi.getContactAsGuest(listingId, captcha.payload());
      if (data.contact_phone) onPhone(data.contact_phone);
      else setError(NO_PHONE_TEXT);
    } catch (err) {
      setError(phoneErrorText(err));
    } finally {
      setLoading(false);
      captcha.bump(); // token is one-time
    }
  };

  return (
    <div ref={boxRef} tabIndex={-1} role="group" aria-label="Перевірка перед показом номера"
      className="space-y-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded-lg" data-testid="guest-phone">
      <p className="text-xs text-muted-foreground">Підтвердіть, що ви не робот, щоб побачити номер.</p>
      {config?.captcha.provider !== 'honeypot' && (
        <div aria-hidden="true" style={{ position: 'absolute', left: '-10000px', width: 1, height: 1, overflow: 'hidden' }}>
          <input type="text" name="website" tabIndex={-1} autoComplete="off" defaultValue=""
            onChange={(e) => captcha.setWebsite(e.target.value)} />
        </div>
      )}
      <Captcha config={config?.captcha ?? null} onToken={captcha.setToken}
        resetKey={captcha.resetKey} onHoneypot={captcha.setWebsite} configFailed={configError} onRetryConfig={retryConfig} />
      <Button type="button" size="lg" onClick={submit} disabled={!captcha.ready || loading} className="w-full font-medium">
        {loading ? 'Завантаження...' : 'Показати номер'}
      </Button>
      {error && (
        <p role="alert" className="flex items-start gap-1.5 text-xs text-destructive">
          <CircleAlert className="size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
          {error}
        </p>
      )}
      <p className="text-xs text-muted-foreground">
        Або <Link href="/login" className="font-medium text-link underline underline-offset-4">увійдіть</Link> — без перевірки.
      </p>
    </div>
  );
}
