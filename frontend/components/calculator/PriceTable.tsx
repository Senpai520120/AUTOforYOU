import { formatDate, formatUsd } from '@/lib/format';
import { DEMO_NOTE_FALLBACK } from '@/lib/site-config';
import type { PriceTableData } from '@/lib/types';

/** Server-rendered, so the figures are in the HTML. Display only: every number comes from the API. */
export default function PriceTable({ table, demoNote }: { table: PriceTableData; demoNote: string | null }) {
  return (
    <section data-testid="price-table" aria-labelledby="price-table-title">
      <h2 id="price-table-title" className="text-xl font-medium text-foreground">Орієнтовна вартість: двигун і рік випуску</h2>
      <p className="mt-2 text-sm text-muted-foreground">
        Бензиновий двигун, ціна на аукціоні {formatUsd(table.auction_price_usd, 0)}. Орієнтовний розрахунок «під ключ»
        на {formatDate(table.rates_date)}
        {table.rates_valid_from && <>, ставки діють з {formatDate(table.rates_valid_from)}</>}.
      </p>
      {table.is_demo && (
        <p className="mt-2 text-sm text-foreground bg-warning/15 border border-warning rounded-md p-2" data-testid="price-table-demo">
          {demoNote ?? DEMO_NOTE_FALLBACK}
        </p>
      )}
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm tabular-nums">
          <thead>
            <tr className="border-b border-border text-muted-foreground">
              <th scope="col" className="py-2 pr-3 text-left font-normal">Двигун, см³</th>
              {table.years.map((year) => <th key={year} scope="col" className="py-2 pl-3 text-right font-normal">{year}</th>)}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row) => (
              <tr key={row.engine_cc} className="border-b border-border last:border-0">
                <th scope="row" className="py-2 pr-3 text-left font-medium">{row.engine_cc}</th>
                {row.totals_usd.map((total, i) => (
                  <td key={table.years[i]} className="py-2 pl-3 text-right whitespace-nowrap">
                    {total === null ? '—' : formatUsd(total, 0)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
