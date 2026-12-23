import { formatDate, formatNumber } from '@/lib/format';
import type { LocalListing } from '@/lib/types';

/** 9.7: collapsed by default; a price that never changed has no history to show. */
export default function PriceHistory({ rows }: { rows: NonNullable<LocalListing['price_history']> }) {
  if (rows.length < 2) return null;
  return (
    <details data-testid="price-history" className="mt-1 text-sm">
      <summary className="min-h-11 cursor-pointer py-3 text-link">Історія ціни</summary>
      <table className="w-full max-w-xs tabular-nums">
        <thead className="sr-only">
          <tr><th scope="col">Дата</th><th scope="col">Ціна</th></tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.changed_at} className="border-b border-border">
              <td className="py-1.5 text-muted-foreground">{formatDate(row.changed_at)}</td>
              <td className="py-1.5 text-right text-foreground">{formatNumber(row.price)} {row.currency}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
