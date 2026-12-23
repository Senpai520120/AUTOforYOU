import Link from 'next/link';
import { Badge } from '@/components/shadcn/badge';
import { formatDate, formatUsd } from '@/lib/format';
import type { LandingListItem } from '@/lib/types';

/** Cards «model - from $X» of the hub and the selection pages. */
export default function ModelCards({ models }: { models: LandingListItem[] }) {
  return (
    <ul className="grid grid-cols-1 sm:grid-cols-2 gap-3" data-testid="landing-index">
      {models.map((l) => (
        <li key={l.slug}>
          <Link href={`/prigon/${l.slug}`} data-testid="landing-index-item"
            className="block bg-card border border-border rounded-xl p-4 shadow-xs transition hover:border-primary hover:shadow-md">
            <span className="block font-medium text-foreground">{l.make} {l.model}</span>
            <span className="mt-2 block text-lg tabular-nums text-foreground">
              від <span data-testid="landing-index-price">{formatUsd(l.total_usd_full ?? l.total_usd, 0)}</span> під ключ
            </span>
            <span className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <Badge variant="outline" className="border-warning bg-warning/15 text-foreground">Орієнтовно</Badge>
              {l.rates_valid_from && <span>ставки від {formatDate(l.rates_valid_from)}</span>}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
