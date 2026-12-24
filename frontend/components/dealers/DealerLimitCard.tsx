'use client';

/** 9.19: the dealer's limit of active ads, the live package and the packages on sale. No online payment yet. */
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { localApi, type DealerLimit } from '@/api/local';
import PartnerBadge from '@/components/dealers/PartnerBadge';
import { Button } from '@/components/shadcn/button';
import { Card } from '@/components/shadcn/card';
import { formatDate, formatNumber } from '@/lib/format';

/** `version` changes when the ads do, so the counter follows the cabinet. */
export default function DealerLimitCard({ version }: { version: string }) {
  const [data, setData] = useState<DealerLimit | null>(null);
  useEffect(() => {
    let alive = true;
    // The card is an extra: the cabinet works without it, so a failure only hides it.
    localApi.dealerLimit().then(d => { if (alive) setData(d); }).catch(() => undefined);
    return () => { alive = false; };
  }, [version]);

  if (!data) return null;
  return (
    <Card role="region" aria-label="Ліміт оголошень" className="mb-4 gap-2 p-4 shadow-none">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-medium text-foreground">
          {data.limit === null
            ? `Активних: ${data.active}. Без обмежень`
            : `Активних: ${data.active} з ${data.limit}`}
        </p>
        {data.is_partner && <PartnerBadge />}
      </div>
      {data.package && (
        <p className="text-sm text-muted-foreground">
          «{data.package.name}» діє до {formatDate(data.package.ends_at)}.
        </p>
      )}
      {data.plans.map(plan => (
        <div key={`${plan.max_active_listings}-${plan.duration_days}`}
          className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2 text-sm">
          <p>
            <strong className="text-foreground">{plan.name}</strong>: {formatNumber(plan.price_uah)} грн за{' '}
            {plan.duration_days} днів, до {plan.max_active_listings} активних оголошень.
          </p>
          <Button asChild variant="outline">
            <Link href="/contacts">Залишити заявку</Link>
          </Button>
        </div>
      ))}
    </Card>
  );
}
