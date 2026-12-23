import { CalcResult } from '@/lib/types';
import BreakdownTable from '@/components/calculator/BreakdownTable';
import RepairEstimate from '@/components/calculator/RepairEstimate';
import DemoBanner from '@/components/ui/DemoBanner';
import LeadForm from '@/components/leads/LeadForm';
import LeadCta from '@/components/leads/LeadCta';
import ShareCalculation from '@/components/calculator/ShareCalculation';
import { ExclusionsList, FeesFreshness } from '@/components/ui/CalcNotes';
import { formatUah, formatUsd } from '@/lib/format';
import { Badge } from '@/components/shadcn/badge';
import { Info } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

interface Props {
  result: CalcResult;
  listingId?: number;
  onNewCalculation?: () => void;
}

export default function CalcBreakdown({ result, listingId, onNewCalculation }: Props) {
  const b = result.breakdown;
  // Q5: м'яка позначка — поки є демо-ставки або правило не звірене з брокером.
  const showEstimateNote = result.is_demo || !result.rules_confirmed;
  return (
    <div className="bg-card text-card-foreground border border-border rounded-xl shadow-sm p-6 md:p-8 mt-6" data-testid="calc-result">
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
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2 rounded-lg bg-muted p-4">
        <span className="text-sm font-medium text-foreground">Разом «під ключ», орієнтовно</span>
        <span className="text-right">
          <span className="block text-3xl font-medium tabular-nums text-foreground">{formatUsd(b.total_usd_full ?? b.total_usd)}</span>
          <span className="block text-sm tabular-nums text-muted-foreground">{formatUah(b.total_uah)}</span>
        </span>
      </div>
      <BreakdownTable breakdown={b} rates={result.applied_rates} />
      <RepairEstimate repair={b.repair} />
      {/* Mobile: the total stays pinned to the bottom of the screen while the breakdown is read. */}
      <div
        className="sticky bottom-0 z-10 -mx-6 mt-4 flex items-baseline justify-between gap-3 border-t border-border bg-card px-6 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] md:hidden"
        data-testid="calc-sticky-total"
      >
        <span className="text-sm text-muted-foreground">Разом, орієнтовно</span>
        <span className="text-right">
          <span className="block text-xl font-medium tabular-nums text-foreground">{formatUsd(b.total_usd_full ?? b.total_usd)}</span>
          <span className="block text-xs tabular-nums text-muted-foreground">{formatUah(b.total_uah)}</span>
        </span>
      </div>
      <LeadCta className="mt-4 w-full sm:w-auto" />
      <ShareCalculation key={result.calculation_id} result={result} />
      <p className="text-xs text-foreground mt-4 bg-warning/15 border border-warning rounded-md p-2">
        #{result.calculation_id} · {result.warning}
      </p>
      <p className="text-xs text-muted-foreground mt-2" data-testid="calc-estimate-note">
        {showEstimateNote && result.estimate_note}
        {result.rates_updated_on && <> Ставки оновлено: {formatDate(result.rates_updated_on)}.</>}
        {result.exchange_rate_date && <> Курс НБУ на {formatDate(result.exchange_rate_date)}.</>}
        {result.rates_validity_date && <> Тарифи на {formatDate(result.rates_validity_date)}.</>}
      </p>
      <FeesFreshness checkedOn={result.fees_checked_on} stale={result.fees_stale} />
      <ExclusionsList items={result.exclusions} />
      <div className="mt-6">
        {result.is_estimate && (
          <p className="text-sm text-muted-foreground mb-3">Сума орієнтовна: точну вартість підтвердить брокер.</p>
        )}
        <LeadForm key={result.calculation_id} source="calculator" calculation={result}
          listingId={listingId} onNew={onNewCalculation} />
      </div>
    </div>
  );
}

function formatDate(iso: string): string {
  const [y, m, d] = iso.split('-');
  return y && m && d ? `${d}.${m}.${y}` : iso;
}
