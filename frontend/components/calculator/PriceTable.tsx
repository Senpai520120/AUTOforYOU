import { formatDate, formatNumber, formatUah, formatUsd } from '@/lib/format';
import { FUEL_LABELS } from '@/lib/labels';
import { DEMO_NOTE_FALLBACK } from '@/lib/site-config';
import type { PriceTableData, PriceTableRow } from '@/lib/types';

interface GridProps {
  caption: string;
  years: number[];
  rows: PriceTableRow[];
  values: (row: PriceTableRow) => (string | null)[];
  format: (value: string) => string;
}

/** Scrolls inside its own box: the page itself never scrolls sideways on a phone. */
function Grid({ caption, years, rows, values, format }: GridProps) {
  return (
    <div className="mt-3 overflow-x-auto" tabIndex={0} role="region" aria-label={caption}>
      <table className="w-full text-sm tabular-nums">
        <caption className="pb-1 text-left font-medium text-foreground">{caption}</caption>
        <thead>
          <tr className="border-b border-border text-muted-foreground">
            <th scope="col" className="py-2 pr-3 text-left font-normal">Двигун, см³</th>
            {years.map((year) => <th key={year} scope="col" className="py-2 pl-3 text-right font-normal">{year}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.engine_cc} className="border-b border-border last:border-0">
              <th scope="row" className="py-2 pr-3 text-left font-medium">{row.engine_cc}</th>
              {values(row).map((value, i) => (
                <td key={years[i]} className="py-2 pl-3 text-right whitespace-nowrap">
                  {value === null ? '—' : format(value)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Server-rendered, so the figures are in the HTML. Display only: every number comes from the API. */
export default function PriceTable({ table, demoNote }: { table: PriceTableData; demoNote: string | null }) {
  const fuel = FUEL_LABELS[table.fuel_type] ?? table.fuel_type;
  const customsGrids = [{ label: fuel, rows: table.rows }];
  if (table.diesel_rows) customsGrids.push({ label: FUEL_LABELS.diesel, rows: table.diesel_rows });
  return (
    <section data-testid="price-table" aria-labelledby="price-table-title">
      <h2 id="price-table-title" className="text-xl font-medium text-foreground">Розмитнення: двигун × рік</h2>
      <p className="mt-2 text-sm text-muted-foreground" data-testid="price-table-note">
        Орієнтовний розрахунок на {formatDate(table.rates_date)}: ціна авто на аукціоні{' '}
        {formatUsd(table.auction_price_usd, 0)}, курс {formatNumber(table.usd_to_uah)} грн за $
        {table.exchange_rate_date && <> (на {formatDate(table.exchange_rate_date)})</>}
        {table.rates_valid_from && <>, ставки діють з {formatDate(table.rates_valid_from)}</>}.
        Розмитнення — це акциз, мито, ПДВ і пенсійний збір, у гривнях.
      </p>
      {table.is_demo && (
        <p className="mt-2 text-sm text-foreground bg-warning/15 border border-warning rounded-md p-2" data-testid="price-table-demo">
          {demoNote ?? DEMO_NOTE_FALLBACK}
        </p>
      )}
      {customsGrids.map((grid) => (
        <Grid key={grid.label} caption={`Розмитнення, ${grid.label.toLowerCase()}`} years={table.years} rows={grid.rows}
          values={(row) => row.customs_uah} format={(value) => formatUah(value, 0)} />
      ))}
      <Grid caption={`Вартість «під ключ», ${fuel.toLowerCase()}`} years={table.years} rows={table.rows}
        values={(row) => row.totals_usd} format={(value) => formatUsd(value, 0)} />
    </section>
  );
}
