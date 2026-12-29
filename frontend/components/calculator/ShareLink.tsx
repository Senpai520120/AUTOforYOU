'use client';
/** A link to the saved snapshot of a calculation (9.24, 10.14): created on demand, can be revoked by the owner. */
import { useState, type ReactNode } from 'react';
import { pricingApi } from '@/api/pricing';
import { apiErrorText } from '@/lib/captcha';
import { formatDate } from '@/lib/format';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Link2, Link2Off } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

interface Props {
  calculationId: number;
  /** A guest's proof that the calculation is theirs; a signed-in owner needs none. */
  calculationToken?: string;
  /** The link that already exists, from the cabinet. */
  initialShareToken?: string | null;
  /** The address of the link once made, null once revoked: the printed sheet shows it. */
  onLinkChange?: (url: string | null) => void;
  /** Other actions shown in the same row. */
  children?: ReactNode;
}

export default function ShareLink({ calculationId, calculationToken, initialShareToken = null, onLinkChange, children }: Props) {
  const [shared, setShared] = useState(!!initialShareToken);
  // Only a guest's link has a term: the guest can revoke it only while this result is on screen.
  const [guestExpiresOn, setGuestExpiresOn] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  // The address is shown when the clipboard is unavailable (http) or forbidden: it is copied manually.
  const [shownUrl, setShownUrl] = useState('');

  const run = async (action: () => Promise<void>, failure: string) => {
    setBusy(true);
    setMessage('');
    setError('');
    setShownUrl('');
    try {
      await action();
    } catch (err) {
      setError(apiErrorText(err, failure));
    } finally {
      setBusy(false);
    }
  };

  const copy = () => run(async () => {
    // Always asked anew (the call is idempotent): the link may have been revoked in another tab.
    const { share_token: token, expires_on: expiresOn } = await pricingApi.share(calculationId, calculationToken);
    setShared(true);
    setGuestExpiresOn(expiresOn);
    // The token goes after `#`: browsers never send that part to a server, so it stays out of logs and Referer.
    const url = `${window.location.origin}/shared-calculation#${token}`;
    onLinkChange?.(url);
    try {
      await navigator.clipboard.writeText(url);
      setMessage('Посилання скопійовано.');
    } catch {
      setShownUrl(url);
    }
  }, 'Не вдалося створити посилання.');

  const revoke = () => run(async () => {
    await pricingApi.revokeShare(calculationId, calculationToken);
    onLinkChange?.(null);
    setShared(false);
    setGuestExpiresOn(null);
    setMessage('Посилання відкликано: воно більше не відкривається.');
  }, 'Не вдалося відкликати посилання.');

  return (
    <div data-testid="share-link">
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" onClick={copy} disabled={busy}>
          <Link2 strokeWidth={ICON_STROKE} aria-hidden="true" />
          Скопіювати посилання на розрахунок
        </Button>
        {shared && (
          <Button type="button" variant="outline" onClick={revoke} disabled={busy}>
            <Link2Off strokeWidth={ICON_STROKE} aria-hidden="true" />
            Відкликати посилання
          </Button>
        )}
        {children}
      </div>
      {guestExpiresOn && (
        <p className="mt-2 text-xs text-muted-foreground" data-testid="share-guest-note">
          Посилання діє до {formatDate(guestExpiresOn)}. Відкликати його можна лише зараз: після оновлення
          сторінки кнопка відкликання зникне.
        </p>
      )}
      {message && <p role="status" className="mt-2 text-sm text-foreground">{message}</p>}
      {error && <p role="alert" className="mt-2 text-sm text-destructive">{error}</p>}
      {shownUrl && (
        <Input readOnly aria-label="Посилання на розрахунок" className="mt-2" value={shownUrl}
          onFocus={(e) => e.target.select()} />
      )}
    </div>
  );
}
