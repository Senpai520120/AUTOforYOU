'use client';
/**
 * Show the seller's phone — one state for the block on the page and the bottom panel (tasks 4.5a, 6.6).
 *
 * Entry: GET /contact/ at once. A guest: `reveal()` only expands the captcha in the block on the page
 * (GuestPhoneReveal); a second captcha and bypassing the check are impossible — the number comes only
 * through `onGuestPhone`.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '@/api/client';
import { localApi } from '@/api/local';
import { trackEvent } from '@/lib/analytics';
import { apiErrorText, isCaptchaFailed } from '@/lib/captcha';

const GENERIC_ERROR = 'Не вдалося завантажити номер. Спробуйте ще раз.';
export const PHONE_BLOCK_ID = 'phone-block';

export const NO_PHONE_TEXT = 'Продавець не вказав номер телефону.';

export function phoneErrorText(err: unknown): string {
  if (isCaptchaFailed(err)) return 'Не вдалося пройти перевірку. Спробуйте ще раз.';
  if (err instanceof ApiError && err.status === 404) return 'Оголошення більше недоступне.';
  if (err instanceof ApiError && (err.status === 429 || err.status === 503)) return apiErrorText(err, GENERIC_ERROR);
  return GENERIC_ERROR;
}

export function usePhoneReveal(listingId: number, isGuest: boolean, authLoading: boolean) {
  const [phone, setPhone] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [guestOpen, setGuestOpen] = useState(false);
  const waitingForAuth = useRef(false); // clicked before we know whether the visitor is signed in
  const inFlight = useRef(false); // a double tap before the re-render does not send a second request

  const onGuestPhone = useCallback((value: string) => {
    setPhone(value);
    trackEvent('phone_reveal', { source: 'listing' });
  }, []);

  const reveal = useCallback(async () => {
    if (phone || inFlight.current) return;
    if (authLoading) {
      waitingForAuth.current = true;
      return;
    }
    if (isGuest) {
      setGuestOpen(true);
      // The captcha is in the block on the page: we show it, we do not draw a second one.
      document.getElementById(PHONE_BLOCK_ID)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      return;
    }
    inFlight.current = true;
    setLoading(true);
    setError('');
    try {
      const data = await localApi.getContact(listingId);
      if (!data.contact_phone) {
        setError(NO_PHONE_TEXT);
        return;
      }
      setPhone(data.contact_phone);
      trackEvent('phone_reveal', { source: 'listing' });
    } catch (err) {
      setError(phoneErrorText(err)); // 429 — the daily limit text from the server
      // the error is visible in the block on the page: we scroll to it (the press could have come from the panel)
      document.getElementById(PHONE_BLOCK_ID)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }, [phone, isGuest, authLoading, listingId]);

  // Without this a signed-in user who clicks early is taken for a guest, and the click is lost.
  useEffect(() => {
    if (authLoading || !waitingForAuth.current) return;
    waitingForAuth.current = false;
    void reveal();
  }, [authLoading, reveal]);

  return { phone, loading, error, guestOpen, reveal, onGuestPhone };
}
