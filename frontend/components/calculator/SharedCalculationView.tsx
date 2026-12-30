'use client';
/** A calculation opened by link (9.24, 10.14): the saved snapshot as it was, nothing is recalculated here. */
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { pricingApi } from '@/api/pricing';
import { ApiError } from '@/api/client';
import type { SharedCalculation } from '@/lib/types';
import BreakdownTable from '@/components/calculator/BreakdownTable';
import PrintButton from '@/components/calculator/PrintButton';
import PrintNote, { VehicleSummary } from '@/components/calculator/PrintNote';
import { ExclusionsList } from '@/components/ui/CalcNotes';
import RepairEstimate from '@/components/calculator/RepairEstimate';
import DemoBanner from '@/components/ui/DemoBanner';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import LoadingState from '@/components/ui/LoadingState';
import { Badge } from '@/components/shadcn/badge';
import { formatDate, formatUah, formatUsd } from '@/lib/format';
import { Info } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

export default function SharedCalculationView() {
  const [data, setData] = useState<SharedCalculation | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(() => {
    // Without a token the server answers as for a wrong one: there is nothing to show.
    void pricingApi.shared(window.location.hash.slice(1))
      .then((found) => { setData(found); setError(null); })
      .catch((failure: unknown) => { setData(null); setError(failure); });
  }, []);

  useEffect(() => {
    load();
    // Another link opened in the same tab changes only the part after `#`.
    window.addEventListener('hashchange', load);
    return () => window.removeEventListener('hashchange', load);
  }, [load]);

  if (error) {
    const gone = error instanceof ApiError && (error.status === 404 || error.status === 400);
    return (
      <div className="max-w-3xl mx-auto">
        {gone ? (
          <EmptyState isPage title="Розрахунок не знайдено" hint="Посилання відкликане, застаріле або скопійоване не повністю."
            action={{ label: 'Порахувати заново', href: '/calculator' }} />
        ) : (
          <ErrorState error={error} onRetry={load} />
        )}
      </div>
    );
  }
  if (!data) return <LoadingState />;

  const b = data.breakdown;
  return (
    <div className="max-w-3xl mx-auto">
      <div className="bg-card text-card-foreground border border-border rounded-xl shadow-sm p-6 md:p-8 print:border-0 print:p-0 print:shadow-none"
        data-testid="shared-calculation" data-print-area>
        <DemoBanner show={data.is_demo} title={data.demo_banner.title} text={data.demo_banner.text} />
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <h1 className="font-medium text-xl text-card-foreground">Розрахунок вартості «під ключ»</h1>
          {data.is_estimate && (
            <Badge variant="outline" data-testid="calc-estimate-badge" className="border-warning bg-warning/15 text-foreground font-medium">
              <Info strokeWidth={ICON_STROKE} aria-hidden="true" />
              Орієнтовно
            </Badge>
          )}
        </div>
        <p className="mb-4 text-sm text-muted-foreground" data-testid="shared-dates">
          Зроблено {formatDate(data.created_at)}.
          {data.rates_date && <> Тарифи на {formatDate(data.rates_date)}.</>}
          {data.exchange_rate_date && <> Курс НБУ на {formatDate(data.exchange_rate_date)}.</>}
          {data.rates_updated_on && <> Ставки оновлено: {formatDate(data.rates_updated_on)}.</>}
        </p>
        <VehicleSummary vehicle={data.vehicle} />
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 rounded-lg bg-muted p-4 print:p-0">
          <span className="text-sm font-medium text-foreground">Разом «під ключ», орієнтовно</span>
          <span className="text-right">
            <span className="block text-3xl font-medium tabular-nums text-foreground">{formatUsd(b.total_usd_full ?? b.total_usd)}</span>
            <span className="block text-sm tabular-nums text-muted-foreground">{formatUah(b.total_uah)}</span>
          </span>
        </div>
        <BreakdownTable breakdown={b} rates={data.applied_rates} />
        <RepairEstimate repair={b.repair} ownLabel="Оцінка автора розрахунку" />
        <ExclusionsList items={data.exclusions} />
        <p className="text-xs text-foreground mt-4 bg-warning/15 border border-warning rounded-md p-2">{data.warning}</p>
        <p className="text-xs text-muted-foreground mt-2">
          {data.estimate_note} Це збережений розрахунок: ставки й курс могли змінитися.
        </p>
        {/* This page is its own share link: the token is in the address. */}
        <PrintNote calculatedOn={data.created_at} usdToUah={data.usd_to_uah} shareUrl={window.location.href} />
        <div className="mt-4 flex flex-wrap items-center gap-4 print:hidden">
          <PrintButton />
          <Link href="/calculator" className="inline-flex min-h-11 items-center text-sm font-medium text-link underline underline-offset-4">
            Порахувати за чинними ставками
          </Link>
        </div>
      </div>
    </div>
  );
}
