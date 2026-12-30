'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { getPayment } from '@/api/payments';

const POLL_ATTEMPTS = 4;
const POLL_INTERVAL_MS = 3000;

type View = 'checking' | 'pending' | 'success' | 'notApplied' | 'failed' | 'unknown';

const TEXT: Record<View, string> = {
  checking: 'Перевіряємо статус оплати...',
  pending: 'Очікуємо підтвердження від LiqPay',
  success: 'Оплату отримано, просування застосовано',
  notApplied: 'Оплату отримано, але просування не застосовано. Напишіть нам і вкажіть номер замовлення:',
  failed: 'Оплата не пройшла',
  unknown: 'Не вдалося перевірити статус оплати',
};

const CLS: Record<View, string> = {
  checking: 'bg-muted text-foreground border-border',
  pending: 'bg-warning/15 text-foreground border-warning',
  success: 'bg-success/10 text-success border-success/40',
  notApplied: 'bg-warning/15 text-foreground border-warning',
  failed: 'bg-destructive/10 text-destructive border-destructive/40',
  unknown: 'bg-muted text-foreground border-border',
};

/**
 * Payment status notice after the return from LiqPay (?payment=<order_id>); pending is polled several times.
 */
export default function PaymentStatusNotice({ orderId, onApplied }: { orderId: string; onApplied?: () => void }) {
  const [view, setView] = useState<View>('checking');

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function check(attempt: number) {
      try {
        const p = await getPayment(orderId);
        if (!alive) return;
        if (p.status === 'completed' && p.applied) {
          setView('success');
          onApplied?.();
          return;
        }
        if (p.status === 'pending' || p.status === 'completed') {
          // The money is in but the effect is not: after the last poll it is waiting for a person, not for LiqPay.
          const paid = p.status === 'completed';
          if (attempt < POLL_ATTEMPTS) {
            setView(paid ? 'checking' : 'pending');
            timer = setTimeout(() => void check(attempt + 1), POLL_INTERVAL_MS);
          } else setView(paid ? 'notApplied' : 'pending');
          return;
        }
        setView('failed');
      } catch {
        if (alive) setView('unknown');
      }
    }

    void check(0);
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
    };
    // onApplied is deliberately outside the dependencies: restarting the polling from a new identity of the
    // callback is not needed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [orderId]);

  return (
    <p
      role="status"
      aria-live="polite"
      data-testid="payment-status"
      className={`mb-4 text-sm border rounded-lg px-3 py-2 ${CLS[view]}`}
    >
      {TEXT[view]}
      {view === 'notApplied' && (
        <> <strong>{orderId}</strong>. <Link href="/contacts" className="underline">Контакти</Link></>
      )}
    </p>
  );
}
