'use client';
import Link from 'next/link';
import { useEffect, useState, type ReactNode } from 'react';
import { apiGet } from '@/api/client';
import type { AppliedRates, SharedBreakdown } from '@/lib/types';
import TermHint, { type TermKey } from '@/components/ui/TermHint';
import { percentFromDecimal } from '@/lib/calc-errors';
import { formatUah, formatUsd } from '@/lib/format';

const PENDING = 'уточнюється менеджером';

// A phone has no room for the UAH column: the sum goes under the USD one. As generated content it is not in the
// DOM twice, and the column itself is back from `sm`.
const UAH_UNDER = 'after:block after:content-[attr(data-uah)] after:text-xs after:font-normal '
  + 'after:text-muted-foreground sm:after:content-none';
const UAH_CELL = 'hidden pl-3 text-right tabular-nums whitespace-nowrap text-muted-foreground sm:table-cell';

/** The price list page answers 404 until it has rows: no link to it before that is known. */
function usePricesPublished(): boolean {
  const [published, setPublished] = useState(false);
  useEffect(() => {
    let alive = true;
    apiGet<{ results: unknown[] }>('/api/v1/content/prices/')
      .then(d => { if (alive) setPublished(d.results.length > 0); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);
  return published;
}

function PendingRow({ label }: { label: ReactNode }) {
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

function Row({ label, usd, uah, term, note }: {
  label: string; usd?: string; uah?: string; term?: TermKey; note?: ReactNode;
}) {
  return (
    <tr className="border-b border-border">
      <td className="py-2.5 pr-3 text-card-foreground text-sm">{note ?? label}{term && <TermHint term={term} label={label} />}</td>
      <td className={`py-2.5 pl-3 text-right text-sm tabular-nums whitespace-nowrap ${UAH_UNDER}`}
        data-uah={uah ? formatUah(uah) : undefined}>{usd ? formatUsd(usd) : '—'}</td>
      <td className={`py-2.5 text-sm ${UAH_CELL}`}>{uah ? formatUah(uah) : '—'}</td>
    </tr>
  );
}

/** The cost table of a calculation: the fresh result, one opened by link, one kept in a lead (old ones lack lines). */
export default function BreakdownTable({ breakdown: b, rates: r }: { breakdown: SharedBreakdown; rates: AppliedRates }) {
  const pricesPublished = usePricesPublished();
  const brokerLabel = (title: string) => pricesPublished
    ? <Link href="/prices" className="text-link underline underline-offset-2">{title}</Link>
    : title;
  return (
    <div className="overflow-x-auto" data-testid="calc-breakdown-scroll">
    <table className="w-full">
      <thead>
        <tr className="text-xs text-muted-foreground">
          <th className="pb-2 text-left font-normal">Стаття</th>
          <th className="pb-2 text-right font-normal">USD<span className="sm:hidden"> / UAH</span></th>
          <th className="hidden pb-2 text-right font-normal sm:table-cell">UAH</th>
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
        <Row label={b.excise_eur ? `Акциз (${b.excise_eur} EUR)` : 'Акциз'} uah={b.excise_uah} term="excise" />
        <Row label={`Мито ${percentFromDecimal(r?.duty_rate)}%`} usd={b.duty_usd} uah={b.duty_uah} term="duty" />
        <Row label={`ПДВ ${percentFromDecimal(r?.vat_rate)}%`} uah={b.vat_uah} term="vat" />
        <Row label={`Пенсійний збір ${percentFromDecimal(r?.pension_fund_rate)}%`} uah={b.pension_fund_uah} term="pension" />
      </tbody>
      <tbody>
        <GroupHead title="Після розмитнення" />
        {/* 2.7: after customs clearance; no rate — «уточнюється менеджером», not included in the total */}
        {b.ua_delivery_pending || b.ua_delivery_usd == null
          ? <PendingRow label="Доставка по Україні" />
          : <Row label="Доставка по Україні" usd={b.ua_delivery_usd} />}
        {b.broker_services_pending || !b.broker_services?.length
          ? <PendingRow label={brokerLabel('Послуги брокера')} />
          : b.broker_services.map(s => (
            <Row key={s.title} label={s.title} note={brokerLabel(s.title)} usd={s.amount_usd} />
          ))}
      </tbody>
      <tfoot>
        <tr className="border-t-2 border-primary">
          <td className="pt-4 text-lg font-medium text-foreground">
            Разом
            <span className="block text-xs font-normal text-muted-foreground">
              (з митом, акцизом, ПДВ і пенсійним збором), орієнтовно
            </span>
          </td>
          <td className={`pt-4 pl-3 text-right text-2xl font-medium tabular-nums whitespace-nowrap text-foreground ${UAH_UNDER}`}
            data-uah={b.total_uah ? formatUah(b.total_uah) : undefined} data-testid="calc-total-usd">
            {formatUsd(b.total_usd_full ?? b.total_usd)}
          </td>
          <td className={`pt-4 text-base ${UAH_CELL}`}>
            {b.total_uah ? formatUah(b.total_uah) : '—'}
          </td>
        </tr>
      </tfoot>
    </table>
    </div>
  );
}
