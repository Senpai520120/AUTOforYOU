'use client';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { servicesApi } from '@/api/services';
import ConfirmAction from '@/components/services/ConfirmAction';
import ErrorState from '@/components/ui/ErrorState';
import LoadMore from '@/components/ui/LoadMore';
import LoadingState from '@/components/ui/LoadingState';
import { apiErrorText } from '@/lib/captcha';
import { formatDateTime } from '@/lib/format';
import { BOOKING_STATUS_LABELS, type MyBooking } from '@/lib/services';
import { usePaginatedList } from '@/lib/usePaginatedList';

export default function MyBookings() {
  const list = usePaginatedList<MyBooking>(servicesApi.myBookings);
  const { items, busy, error, load } = list;
  const [actionError, setActionError] = useState('');
  // Read once per mount: a button for a time that has just passed is refused by the server anyway.
  const [now] = useState(() => Date.now());

  useEffect(() => { load(); }, [load]);

  const cancel = useCallback(async (id: number) => {
    setActionError('');
    try {
      await servicesApi.cancelBooking(id);
      load();
    } catch (e) {
      setActionError(apiErrorText(e, 'Не вдалося скасувати запис.'));
    }
  }, [load]);

  if (busy) return <LoadingState />;
  if (error) return <ErrorState error={error} onRetry={load} />;
  if (items.length === 0) return null;

  return (
    <section aria-labelledby="my-bookings" className="mb-8 space-y-3">
      <h2 id="my-bookings" className="text-lg font-medium text-foreground">Мої записи на час</h2>
      <ul className="space-y-2">
        {items.map(item => (
          <li key={item.id} data-testid="my-booking" className="space-y-1 rounded-xl border border-border bg-card p-4 text-sm">
            <p className="font-medium text-foreground">
              {formatDateTime(item.starts_at)} · {BOOKING_STATUS_LABELS[item.status]}
            </p>
            <Link href={`/services/pro/${item.master}`} className="text-link underline">{item.master_name}</Link>
            {(item.status === 'proposed' || item.status === 'confirmed') && Date.parse(item.starts_at) > now && (
              <p>
                <ConfirmAction label="Скасувати запис" title="Скасувати запис?" onConfirm={() => cancel(item.id)}
                  message={`Запис на ${formatDateTime(item.starts_at)} буде скасовано.`} />
              </p>
            )}
          </li>
        ))}
      </ul>
      {actionError && <p role="alert" className="text-sm text-destructive">{actionError}</p>}
      <LoadMore list={list} />
    </section>
  );
}
