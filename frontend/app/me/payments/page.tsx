'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useRequireAuth } from '@/lib/use-require-auth';
import { ApiError } from '@/api/client';
import { getMyPayments, getPaymentsConfig } from '@/api/payments';
import type { PaginatedResponse, PaymentHistoryItem } from '@/lib/types';
import { formatDateLong, formatMoney } from '@/lib/format';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import PromoteModal from '@/components/local/PromoteModal';

const STATUS_CLASS: Record<PaymentHistoryItem['status'], string> = {
  pending: 'bg-warning/15 text-foreground',
  completed: 'bg-success/10 text-success',
  failed: 'bg-destructive/10 text-destructive',
  reversed: 'bg-muted text-muted-foreground',
};

function formatDate(iso: string): string {
  return formatDateLong(iso);
}

// Один <table> без дубля розмітки: на вузькому екрані рядки стають картками, підписи - з data-label.
const CELL = 'px-3 py-2 block md:table-cell before:content-[attr(data-label)] before:block before:text-xs '
  + 'before:text-muted-foreground md:before:hidden';

export default function MyPaymentsPage() {
  const { user, loading } = useRequireAuth();
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [data, setData] = useState<PaginatedResponse<PaymentHistoryItem> | null>(null);
  const [page, setPage] = useState(1);
  const [fetching, setFetching] = useState(true);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [repeat, setRepeat] = useState<{ listingId: number; title: string } | null>(null);

  // Індикатор завантаження вмикає той, хто викликає (зміна сторінки, повтор): з ефекту setState синхронно не викликаємо.
  const load = useCallback(async (nextPage: number) => {
    try {
      // Спочатку конфіг: при вимкнених платежах mine/ не викликаємо (там 404).
      const config = await getPaymentsConfig().catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 404) return { enabled: false };
        throw err;
      });
      setEnabled(config.enabled);
      if (config.enabled) setData(await getMyPayments(nextPage));
    } catch (err) {
      setLoadError(err);
    } finally {
      setFetching(false);
    }
  }, []);

  useEffect(() => {
    if (user) void load(page);
  }, [user, page, load]);

  const goToPage = (nextPage: number) => {
    setFetching(true);
    setPage(nextPage);
  };
  const retry = () => {
    setFetching(true);
    setLoadError(null);
    void load(page);
  };

  if (loading || !user) return <LoadingState />;

  return (
    <div className="max-w-3xl mx-auto">
      <CabinetBackLink />
      <h1 className="text-2xl font-medium text-foreground mb-4">Платежі</h1>
      {fetching && !data && !loadError && <LoadingState />}
      {loadError != null && <ErrorState error={loadError} onRetry={retry} />}
      {!loadError && enabled === false && (
        <EmptyState title="Платні послуги тимчасово недоступні" hint="Історія платежів з'явиться після їх увімкнення." />
      )}
      {!loadError && enabled && data && data.results.length === 0 && (
        <EmptyState title="Платежів ще не було" />
      )}
      {!loadError && enabled && data && data.results.length > 0 && (
        <>
          <div tabIndex={0} role="region" aria-labelledby="payments-caption" className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <caption id="payments-caption" className="sr-only">Історія платежів</caption>
              <thead className="hidden md:table-header-group text-muted-foreground">
                <tr>
                  <th scope="col" className="px-3 py-2 font-medium">Дата</th>
                  <th scope="col" className="px-3 py-2 font-medium">Послуга</th>
                  <th scope="col" className="px-3 py-2 font-medium">Оголошення</th>
                  <th scope="col" className="px-3 py-2 font-medium">Сума</th>
                  <th scope="col" className="px-3 py-2 font-medium">Статус</th>
                </tr>
              </thead>
              <tbody>
                {data.results.map((p) => (
                  <tr key={p.order_id} data-testid="payment-row"
                    className="block md:table-row border border-border rounded-xl md:border-0 md:border-t mb-3 md:mb-0">
                    <td data-label="Дата" className={CELL}>{formatDate(p.created_at)}</td>
                    <td data-label="Послуга" className={CELL}>{p.tariff ?? p.purpose_label}</td>
                    <td data-label="Оголошення" className={CELL}>
                      {p.local_listing_id && p.local_listing_title ? (
                        <Link href={`/local/${p.local_listing_id}`} className="text-link hover:underline">
                          {p.local_listing_title}
                        </Link>
                      ) : '—'}
                    </td>
                    <td data-label="Сума" className={`${CELL} whitespace-nowrap`}>{formatMoney(p.amount, p.currency)}</td>
                    <td data-label="Статус" className={CELL}>
                      <span className={`text-xs px-2 py-0.5 rounded-sm font-medium ${STATUS_CLASS[p.status] ?? ''}`}>
                        {p.status_label}
                      </span>
                      {p.status === 'completed' && (
                        <Link href={`/me/payments/${encodeURIComponent(p.order_id)}`}
                          className="mt-1 block text-xs text-link hover:underline">
                          Підтвердження<span className="sr-only"> платежу {p.order_id}</span>
                        </Link>
                      )}
                      {p.can_repeat && p.local_listing_id && p.local_listing_title && (
                        <button type="button" className="mt-1 block min-h-11 text-left text-xs text-link hover:underline"
                          onClick={() => setRepeat({ listingId: p.local_listing_id!, title: p.local_listing_title! })}>
                          Оплатити ще раз<span className="sr-only"> просування {p.local_listing_title}</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {(data.previous || data.next) && (
            <div className="mt-4 flex items-center justify-between text-sm">
              <button type="button" disabled={!data.previous || fetching} onClick={() => goToPage(page - 1)}
                className="min-h-11 px-3 text-link disabled:text-muted-foreground">
                ← Раніше
              </button>
              <span className="text-muted-foreground">Сторінка {page}</span>
              <button type="button" disabled={!data.next || fetching} onClick={() => goToPage(page + 1)}
                className="min-h-11 px-3 text-link disabled:text-muted-foreground">
                Далі →
              </button>
            </div>
          )}
        </>
      )}
      {repeat && (
        <PromoteModal listingId={repeat.listingId} listingTitle={repeat.title} onClose={() => setRepeat(null)} />
      )}
    </div>
  );
}
