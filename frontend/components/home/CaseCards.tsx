import { formatUsd } from '@/lib/format';
import type { ImportCaseRow } from '@/lib/types';

/** The sign is spelled out: «more than planned» must not depend on colour. */
function differenceText(value: string): string {
  const n = Number(value);
  const sign = n > 0 ? '+' : n < 0 ? '−' : '';
  return `${sign}${formatUsd(Math.abs(n))}`;
}

/** Cards of «plan versus fact»: the amounts and the difference come from the API as they are. */
export default function CaseCards({ cases }: { cases: ImportCaseRow[] }) {
  return (
    <ul className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {cases.map((c, i) => (
        <li key={i} className="rounded-xl border border-border bg-card p-4" data-testid="case-card">
          <h3 className="font-medium text-card-foreground">{c.title}</h3>
          <dl className="mt-3 grid grid-cols-3 gap-2 text-sm">
            <div>
              <dt className="text-muted-foreground">За розрахунком</dt>
              <dd className="tabular-nums text-card-foreground">{formatUsd(c.planned_usd)}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Фактично</dt>
              <dd className="tabular-nums text-card-foreground">{formatUsd(c.actual_usd)}</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">Різниця</dt>
              <dd className="tabular-nums text-card-foreground" data-testid="case-difference">{differenceText(c.difference_usd)}</dd>
            </div>
          </dl>
          {c.comment && <p className="mt-3 text-sm text-muted-foreground whitespace-pre-line">{c.comment}</p>}
        </li>
      ))}
    </ul>
  );
}
