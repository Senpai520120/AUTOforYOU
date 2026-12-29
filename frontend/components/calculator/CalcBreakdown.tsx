'use client';
import { useState } from 'react';
import { CalcResult } from '@/lib/types';
import PrintNote, { VehicleSummary, type PrintedVehicle } from '@/components/calculator/PrintNote';
import BreakdownTable from '@/components/calculator/BreakdownTable';
import RepairEstimate from '@/components/calculator/RepairEstimate';
import RateWarning from '@/components/calculator/RateWarning';
import DemoBanner from '@/components/ui/DemoBanner';
import LeadForm from '@/components/leads/LeadForm';
import LeadCta from '@/components/leads/LeadCta';
import ShareCalculation from '@/components/calculator/ShareCalculation';
import { ExclusionsList, FeesFreshness } from '@/components/ui/CalcNotes';
import { formatUah, formatUsd, formatIsoDay } from '@/lib/format';
import { Badge } from '@/components/shadcn/badge';
import { Info } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

interface Props {
  result: CalcResult;
  listingId?: number;
  /** The car as it was submitted; the answer of the calculator does not repeat it. */
  vehicle?: PrintedVehicle;
  /** Calculated over the general estimate route: the visitor chose no state or location. */
  generalRoute?: boolean;
  onNewCalculation?: () => void;
}

export default function CalcBreakdown({ result, listingId, vehicle, generalRoute, onNewCalculation }: Props) {
  // Kept with the id of its calculation: a new result must not print the link of the previous one.
  const [link, setLink] = useState<{ id: number; url: string | null } | null>(null);
  const b = result.breakdown;
  // Q5: soft mark — while there are demo rates or the rule is not yet checked with the broker.
  const showEstimateNote = result.is_demo || !result.rules_confirmed;
  return (
    <div className="bg-card text-card-foreground border border-border rounded-xl shadow-sm p-6 md:p-8 mt-6 print:mt-0 print:border-0 print:p-0 print:shadow-none"
      data-testid="calc-result" data-print-area>
      <DemoBanner show={result.is_demo} title={result.demo_banner.title} text={result.demo_banner.text} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <h3 className="font-medium text-xl text-card-foreground">Деталізація вартості «під ключ»</h3>
        {result.is_estimate && (
          <Badge variant="outline" data-testid="calc-estimate-badge" className="border-warning bg-warning/15 text-foreground font-medium">
            <Info strokeWidth={ICON_STROKE} aria-hidden="true" />
            Орієнтовно
          </Badge>
        )}
      </div>
      <RateWarning calculation={result} />
      {vehicle && <VehicleSummary vehicle={vehicle} />}
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 rounded-lg bg-muted p-4 print:p-0">
        <span className="text-sm font-medium text-foreground">Разом «під ключ», орієнтовно</span>
        <span className="text-right">
          <span className="block text-3xl font-medium tabular-nums text-foreground">{formatUsd(b.total_usd_full ?? b.total_usd)}</span>
          <span className="block text-sm tabular-nums text-muted-foreground">{formatUah(b.total_uah)}</span>
        </span>
      </div>
      {generalRoute && (
        <p className="-mt-2 mb-4 text-sm text-muted-foreground" data-testid="calc-general-route">
          Маршрут: орієнтовний, без вибору штату. Вкажіть штат чи локацію майданчика, щоб уточнити доставку.
        </p>
      )}
      <BreakdownTable breakdown={b} rates={result.applied_rates} />
      <RepairEstimate repair={b.repair} />
      {/* Mobile: the total stays pinned to the bottom of the screen while the breakdown is read. */}
      <div
        className="sticky bottom-0 z-10 -mx-6 mt-4 flex items-baseline justify-between gap-3 border-t border-border bg-card px-6 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] md:hidden print:hidden"
        data-testid="calc-sticky-total"
      >
        <span className="text-sm text-muted-foreground">Разом, орієнтовно</span>
        <span className="text-right">
          <span className="block text-xl font-medium tabular-nums text-foreground">{formatUsd(b.total_usd_full ?? b.total_usd)}</span>
          <span className="block text-xs tabular-nums text-muted-foreground">{formatUah(b.total_uah)}</span>
        </span>
      </div>
      <LeadCta className="mt-4 w-full sm:w-auto print:hidden" />
      <ShareCalculation key={result.calculation_id} result={result}
        onLinkChange={(url) => setLink({ id: result.calculation_id, url })} />
      <p className="text-xs text-foreground mt-4 bg-warning/15 border border-warning rounded-md p-2">
        Розрахунок №{result.calculation_id} · {result.warning}
      </p>
      <p className="text-xs text-muted-foreground mt-2" data-testid="calc-estimate-note">
        {showEstimateNote && result.estimate_note}
        {result.rates_updated_on && <> Ставки оновлено: {formatIsoDay(result.rates_updated_on)}.</>}
        {result.exchange_rate_date && <> Курс НБУ на {formatIsoDay(result.exchange_rate_date)}.</>}
        {result.rates_validity_date && <> Тарифи на {formatIsoDay(result.rates_validity_date)}.</>}
      </p>
      <FeesFreshness checkedOn={result.fees_checked_on} stale={result.fees_stale} />
      <ExclusionsList items={result.exclusions} />
      <PrintNote calculatedOn={result.rates_validity_date} usdToUah={result.usd_to_uah}
        shareUrl={link?.id === result.calculation_id ? link.url : null} />
      <div className="mt-6 print:hidden">
        {result.is_estimate && (
          <p className="text-sm text-muted-foreground mb-3">Сума орієнтовна: точну вартість підтвердить брокер.</p>
        )}
        <LeadForm source="calculator" calculation={result}
          listingId={listingId} onNew={onNewCalculation} />
      </div>
    </div>
  );
}
