'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { servicesApi } from '@/api/services';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import LoadingState from '@/components/ui/LoadingState';
import { apiErrorText } from '@/lib/captcha';
import { formatDateTime } from '@/lib/format';
import { BOOKING_STATUS_LABELS, SLOT_DURATIONS, type MasterSlot } from '@/lib/services';
import { useRequireAuth } from '@/lib/use-require-auth';

/** The master's free time and the clients' proposals on it. All times are Kyiv time. */
export default function BookingCalendarPage() {
  const { user, loading } = useRequireAuth();
  const [slots, setSlots] = useState<MasterSlot[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [actionError, setActionError] = useState('');

  const load = useCallback(() => {
    setError(null);
    servicesApi.bookingSlots().then(setSlots).catch(setError);
  }, []);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  if (loading || !user) return <LoadingState />;

  const act = async (action: () => Promise<unknown>) => {
    setActionError('');
    try {
      await action();
      load();
    } catch (e) {
      setActionError(apiErrorText(e, 'Не вдалося виконати дію.'));
    }
  };

  const add = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    // No offset on purpose: the server reads the value as Kyiv time, wherever the browser is.
    void act(() => servicesApi.addSlot(String(data.get('starts_at')), Number(data.get('duration'))));
  };

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Link href="/me" className="hover:text-link">Кабінет</Link>
        <span>/</span>
        <span>Календар запису</span>
      </div>
      <h1 className="text-xl font-medium text-foreground">Календар запису</h1>
      <form onSubmit={add} className="flex flex-wrap items-end gap-2" data-testid="slot-form">
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Вільний час (за Києвом)</span>
          <input name="starts_at" type="datetime-local" required className={FIELD_CLASS} />
        </label>
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Тривалість</span>
          <select name="duration" defaultValue={60} className={FIELD_CLASS}>
            {SLOT_DURATIONS.map(([minutes, label]) => <option key={minutes} value={minutes}>{label}</option>)}
          </select>
        </label>
        <Button type="submit">Відкрити час</Button>
      </form>
      {actionError && <p role="alert" className="text-sm text-destructive">{actionError}</p>}
      {error ? <ErrorState error={error} onRetry={load} />
        : !slots ? <LoadingState />
        : slots.length === 0 ? <EmptyState title="Вільний час ще не відкрито" />
        : (
          <ul className="space-y-3">
            {slots.map(slot => (
              <li key={slot.id} data-testid="slot" className="space-y-2 rounded-xl border border-border bg-card p-4 text-sm">
                <p className="font-medium text-foreground">{formatDateTime(slot.starts_at)}</p>
                {slot.booking ? (
                  <>
                    <p className="text-foreground">
                      {slot.booking.client_name} · {BOOKING_STATUS_LABELS[slot.booking.status]}
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {slot.booking.status === 'proposed' && (
                        <Button type="button" size="sm"
                          onClick={() => act(() => servicesApi.confirmBooking(slot.booking!.id))}>Підтвердити</Button>
                      )}
                      <Button type="button" size="sm" variant="outline"
                        onClick={() => act(() => servicesApi.declineBooking(slot.booking!.id))}>Відхилити</Button>
                    </div>
                  </>
                ) : (
                  <Button type="button" size="sm" variant="outline"
                    onClick={() => act(() => servicesApi.deleteSlot(slot.id))}>Прибрати</Button>
                )}
              </li>
            ))}
          </ul>
        )}
    </div>
  );
}
