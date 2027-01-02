'use client';
import Link from 'next/link';
import { useState } from 'react';
import { servicesApi } from '@/api/services';
import { ApiError } from '@/api/client';
import { Button } from '@/components/shadcn/button';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import { apiErrorText } from '@/lib/captcha';
import { isEmailNotVerified } from '@/lib/email-verify';
import { formatDateTime } from '@/lib/format';
import type { BookingSlot } from '@/lib/services';
import { useSignedInAction } from '@/lib/use-signed-in-action';
import { useSingleFlight } from '@/lib/use-single-flight';
import { useSiteConfig } from '@/lib/use-site-config';

/** Free time of a master on his page; the server decides who may see it. */
export default function BookingPicker({ proId, hasPhone }: { proId: number; hasPhone: boolean }) {
  const enabled = useSiteConfig()?.service_booking_enabled === true;
  const signedIn = useSignedInAction({ returnHere: true });
  const [slots, setSlots] = useState<BookingSlot[] | null>(null);
  const [error, setError] = useState('');
  const [sent, setSent] = useState(false);
  const [notVerified, setNotVerified] = useState(false);
  const once = useSingleFlight();

  if (!enabled) return null;

  const fail = (e: unknown) => {
    if (isEmailNotVerified(e)) return setNotVerified(true);
    // The other 403 explains who may book, so its own text is shown instead of the general one.
    setError(e instanceof ApiError && e.status === 403
      ? `Записатися можна після того, як ви обрали майстра в стрічці${hasPhone ? ' або відкрили його телефон' : ''}.`
      : apiErrorText(e, 'Не вдалося виконати дію.'));
  };

  const load = () => {
    setError('');
    servicesApi.freeSlots(proId).then(setSlots).catch(fail);
  };

  const book = (slot: number) => once(async () => {
    setError('');
    try {
      await servicesApi.bookSlot(slot);
      setSent(true);
    } catch (e) {
      fail(e);
      // A refused time (taken, passed, removed) must not stay a button: the server says what is free now.
      servicesApi.freeSlots(proId).then(setSlots).catch(() => undefined);
    }
  });

  return (
    <section aria-labelledby="pro-booking" className="space-y-2 rounded-xl border border-border bg-card p-4">
      <h2 id="pro-booking" className="text-lg font-medium text-foreground">Записатися на час</h2>
      {sent ? (
        <p role="status" className="text-sm text-foreground">Запис надіслано. Майстер підтвердить або відхилить його.</p>
      ) : !slots ? (
        <Button type="button" variant="outline" onClick={() => signedIn(load)}>Показати вільний час</Button>
      ) : slots.length === 0 ? (
        <p className="text-sm text-muted-foreground">Вільного часу поки немає.</p>
      ) : (
        <ul className="flex flex-wrap gap-2">
          {slots.map(slot => (
            <li key={slot.id}>
              <Button type="button" variant="outline" onClick={() => book(slot.id)}>
                {formatDateTime(slot.starts_at)}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {notVerified && (
        <>
          <EmailNotVerified />
          <Link href="/me" className="inline-flex min-h-11 items-center text-sm text-link underline">
            Підтвердити email у кабінеті
          </Link>
        </>
      )}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </section>
  );
}
