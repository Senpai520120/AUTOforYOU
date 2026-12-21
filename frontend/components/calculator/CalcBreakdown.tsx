import { CalcResult } from '@/lib/types';
import TermHint, { type TermKey } from '@/components/ui/TermHint';
import DemoBanner from '@/components/ui/DemoBanner';
import LeadForm from '@/components/leads/LeadForm';
import LeadCta from '@/components/leads/LeadCta';
import { percentFromDecimal } from '@/lib/calc-errors';
import { ExclusionsList, FeesFreshness } from '@/components/ui/CalcNotes';
import { formatUah, formatUsd } from '@/lib/format';
import { Badge } from '@/components/shadcn/badge';
import { Info } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

const PENDING = 'уточнюється менеджером';

function PendingRow({ label }: { label: string }) {
  return (
    <tr className="border-b border-border">
      <td className="py-2.5 pr-3 text-card-foreground text-sm">{label}</td>
      <td colSpan={2} className="py-2.5 text-right text-sm text-muted-foreground">{PENDING}</td>
    </tr>
  );
}

function GroupHead({ title }: { title: string }) {
  return (
    <tr>
      <th scope="rowgroup" colSpan={3} className="pt-5 pb-1 text-left text-sm font-medium text-foreground">{title}</th>
    </tr>
  );
}

function Row({ label, usd, uah, term }: { label: string; usd?: string; uah?: string; term?: TermKey }) {
  return (
    <tr className="border-b border-border">
      <td className="py-2.5 pr-3 text-card-foreground text-sm">{label}{term && <TermHint term={term} label={label} />}</td>
      <td className="py-2.5 pl-3 text-right text-sm tabular-nums whitespace-nowrap">{usd ? formatUsd(usd) : '—'}</td>
      <td className="py-2.5 pl-3 text-right text-sm tabular-nums whitespace-nowrap text-muted-foreground">{uah ? formatUah(uah) : '—'}</td>
    </tr>
  );
}

interface Props {
  result: CalcResult;
  listingId?: number;
  onNewCalculation?: () => void;
}

export default function CalcBreakdown({ result, listingId, onNewCalculation }: Props) {
  const b = result.breakdown;
  const r = result.applied_rates;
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
      <div className="overflow-x-auto" data-testid="calc-breakdown-scroll">
      <table className="w-full">
        <thead>
          <tr className="text-xs text-muted-foreground">
            <th className="pb-2 text-left font-normal">Стаття</th>
            <th className="pb-2 text-right font-normal">USD</th>
            <th className="pb-2 text-right font-normal">UAH</th>
          </tr>
        </thead>
        <tbody>
          <GroupHead title="Авто на аукціоні" />
          <Row label="Ціна аукціону" usd={b.auction_price_usd} />
          <Row label="Аукціонний збір" usd={b.auction_fee_usd} />
        </tbody>
        <tbody>
          <GroupHead title="Доставка" />
          <Row label="Логістика США" usd={b.us_land_usd} />
          <Row label="Морський фрахт" usd={b.ocean_freight_usd} />
          <Row label="Доставка ЄС → UA" usd={b.eu_to_ua_usd} />
        </tbody>
        <tbody>
          <GroupHead title="Розмитнення" />
          <Row label={`Акциз (${b.excise_eur} EUR)`} uah={b.excise_uah} term="excise" />
          <Row label={`Мито ${percentFromDecimal(r?.duty_rate)}%`} usd={b.duty_usd} uah={b.duty_uah} term="duty" />
          <Row label={`ПДВ ${percentFromDecimal(r?.vat_rate)}%`} uah={b.vat_uah} term="vat" />
          <Row label={`Пенсійний збір ${percentFromDecimal(r?.pension_fund_rate)}%`} uah={b.pension_fund_uah} term="pension" />
        </tbody>
        <tbody>
          <GroupHead title="Після розмитнення" />
          {/* 2.7: після розмитнення; немає тарифу — «уточнюється менеджером», у підсумок не входить */}
          {b.ua_delivery_pending || b.ua_delivery_usd == null
            ? <PendingRow label="Доставка по Україні" />
            : <Row label="Доставка по Україні" usd={b.ua_delivery_usd} />}
          {b.broker_services_pending || !b.broker_services?.length
            ? <PendingRow label="Послуги брокера" />
            : b.broker_services.map(s => <Row key={s.title} label={s.title} usd={s.amount_usd} />)}
        </tbody>
        <tfoot>
          <tr className="border-t-2 border-primary">
            <td className="pt-4 text-lg font-medium text-foreground">
              Разом
              <span className="block text-xs font-normal text-muted-foreground">
                (з митом, акцизом, ПДВ і пенсійним збором), орієнтовно
              </span>
            </td>
            <td className="pt-4 pl-3 text-right text-2xl font-medium tabular-nums whitespace-nowrap text-foreground" data-testid="calc-total-usd">
              {formatUsd(b.total_usd_full ?? b.total_usd)}
            </td>
            <td className="pt-4 pl-3 text-right text-base tabular-nums whitespace-nowrap text-muted-foreground">
              {formatUah(b.total_uah)}
            </td>
          </tr>
        </tfoot>
      </table>
      </div>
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
        <LeadForm key={result.calculation_id} source="calculator" calculationId={result.calculation_id}
          listingId={listingId} onNew={onNewCalculation} />
      </div>
    </div>
  );
}

function formatDate(iso: string): string {
  const [y, m, d] = iso.split('-');
  return y && m && d ? `${d}.${m}.${y}` : iso;
}
