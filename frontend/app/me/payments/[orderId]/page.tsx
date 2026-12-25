'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { Printer } from 'lucide-react';
import { useRequireAuth } from '@/lib/use-require-auth';
import { ApiError } from '@/api/client';
import { getPaymentReceipt } from '@/api/payments';
import type { PaymentReceipt } from '@/lib/types';
import { formatDateLong, formatMoney } from '@/lib/format';
import { ICON_STROKE } from '@/lib/utils';
import { Button } from '@/components/shadcn/button';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';

/** 9.14: a printable confirmation of one's own completed payment. Not a fiscal receipt. */
export default function PaymentReceiptPage() {
  const { user, loading } = useRequireAuth();
  const { orderId } = useParams<{ orderId: string }>();
  const [receipt, setReceipt] = useState<PaymentReceipt | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(() => {
    getPaymentReceipt(orderId).then(setReceipt).catch(setError);
  }, [orderId]);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  if (loading || !user) return <LoadingState />;
  const missing = error instanceof ApiError && error.status === 404;

  const rows: [string, string | null][] = receipt ? [
    ['Номер', receipt.order_id],
    ['Дата замовлення', formatDateLong(receipt.created_at)],
    ['Дата оплати', receipt.paid_at && formatDateLong(receipt.paid_at)],
    ['Послуга', receipt.tariff ?? receipt.purpose_label],
    ['Сума', formatMoney(receipt.amount, receipt.currency)],
    ['Оголошення', receipt.local_listing_title],
    ['Статус', receipt.status_label],
  ] : [];

  return (
    <div className="max-w-xl mx-auto">
      <Link href="/me/payments" className="text-sm text-link hover:underline print:hidden">← Платежі</Link>
      {error != null && (missing
        ? <EmptyState title="Підтвердження немає" hint="Воно є лише для ваших оплачених платежів." />
        : <ErrorState error={error} onRetry={() => { setError(null); load(); }} />)}
      {!error && !receipt && <LoadingState />}
      {!error && receipt && (
        <>
          <article data-print-area className="mt-3 rounded-xl border border-border bg-card p-5 print:border-0">
            <h1 className="text-2xl font-medium text-foreground">Підтвердження оплати</h1>
            <p className="text-sm text-muted-foreground">AUTOforYOU</p>
            <dl className="mt-4 divide-y divide-border text-sm">
              {rows.filter(([, value]) => value).map(([label, value]) => (
                <div key={label} className="flex flex-wrap justify-between gap-x-4 py-2">
                  <dt className="text-muted-foreground">{label}</dt>
                  <dd className="min-w-0 break-all text-right text-foreground">{value}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-4 text-xs text-muted-foreground">
              Це не фіскальний чек, а довідка про платіж для вашого обліку.
            </p>
          </article>
          <Button type="button" className="mt-4 print:hidden" onClick={() => window.print()}>
            <Printer strokeWidth={ICON_STROKE} aria-hidden="true" />
            Надрукувати
          </Button>
        </>
      )}
    </div>
  );
}
