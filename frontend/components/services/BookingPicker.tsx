'use client';
import { useState } from 'react';
import { servicesApi } from '@/api/services';
import { ApiError } from '@/api/client';
import { Button } from '@/components/shadcn/button';
import { apiErrorText } from '@/lib/captcha';
import { formatDateTime } from '@/lib/format';
import type { BookingSlot } from '@/lib/services';
import { useSignedInAction } from '@/lib/use-signed-in-action';
import { useSingleFlight } from '@/lib/use-single-flight';
import { useSiteConfig } from '@/lib/use-site-config';

/** Free time of a master on his page; the server decides who may see it. */
export default function BookingPicker({ proId }: { proId: number }) {
  const enabled = useSiteConfig()?.service_booking_enabled === true;
  const signedIn = useSignedInAction({ returnHere: true });
  const [slots, setSlots] = useState<BookingSlot[] | null>(null);
  const [error, setError] = useState('');
  const [sent, setSent] = useState(false);
  const once = useSingleFlight();

  if (!enabled) return null;

  const fail = (e: unknown) => setError(
    // The 403 explains who may book, so its own text is shown instead of the general one.
    e instanceof ApiError && e.status === 403
      ? 'Записатися можна після того, як ви обрали майстра в стрічці або відкрили його телефон.'
      : apiErrorText(e, 'Не вдалося виконати дію.'));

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
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </section>
  );
}
