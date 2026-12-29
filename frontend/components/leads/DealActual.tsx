'use client';
import { useState } from 'react';
import { brokerLeadsApi } from '@/api/leads';
import { formatNumber, formatUsd } from '@/lib/format';
import type { DealComparison, DealFigures } from '@/lib/types';
import type { LeadToolProps } from './lead-tools';

/** Same as DEAL_COMMENT_MAX_LENGTH on the server. */
const COMMENT_MAX = 500;

/** The sign and a word, so the meaning does not depend on colour. */
function Difference({ difference, percent }: DealFigures) {
  if (difference === null) return <>—</>;
  const value = Number(difference);
  if (value === 0) return <>як у розрахунку</>;
  const sign = value > 0 ? '+' : '−';
  return (
    <>
      <span className="block whitespace-nowrap">{sign}{formatUsd(Math.abs(value))}</span>
      <span className="block">
        {percent !== null && `${sign}${formatNumber(Math.abs(Number(percent)), 1)}%, `}{value > 0 ? 'дорожче' : 'дешевше'}
      </span>
    </>
  );
}

function Comparison({ deal }: { deal: DealComparison }) {
  const money = (value: string | null) => (value === null ? '—' : formatUsd(value));
  const rows = [
    ...deal.lines.filter((l) => l.plan !== null || l.actual !== null),
    { key: 'total', label: 'Разом', ...deal.total },
  ];
  return (
    <div className="overflow-x-auto">
      <table data-testid="deal-comparison" className="w-full text-xs sm:text-sm">
        <caption className="sr-only">Розрахунок і фактичні витрати</caption>
        <thead>
          <tr className="text-muted-foreground text-right">
            <th scope="col" className="text-left font-normal py-1 pr-2">Стаття</th>
            <th scope="col" className="font-normal py-1 px-1">Розрахунок</th>
            <th scope="col" className="font-normal py-1 px-1">Факт</th>
            <th scope="col" className="font-normal py-1 pl-1">Різниця</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} className={`border-t border-border text-right align-top ${row.key === 'total' ? 'font-medium' : ''}`}>
              <th scope="row" className="text-left font-normal py-1 pr-2">{row.label}</th>
              <td className="py-1 px-1">{deal.has_calculation ? money(row.plan) : 'розрахунку немає'}</td>
              <td className="py-1 px-1">{money(row.actual)}</td>
              <td className="py-1 pl-1"><Difference {...row} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function DealActual({ lead, deal, busy, act }: LeadToolProps & { deal: DealComparison }) {
  const [amounts, setAmounts] = useState(() => Object.fromEntries(deal.lines.map((l) => [l.key, l.actual ?? ''])));
  const [comment, setComment] = useState(deal.comment);
  const saved = deal.total.actual !== null;

  return (
    <div className="space-y-4 text-sm">
      {deal.editable && (
        <form method="post" onSubmit={(e) => {
          e.preventDefault();
          const lines = Object.fromEntries(Object.entries(amounts).map(([key, value]) => [key, value || null]));
          void act(() => brokerLeadsApi.saveActual(lead.id, { ...lines, comment: comment.trim() }));
        }}>
          <p className="text-muted-foreground mb-3">Суми в доларах США. Порожнє поле означає, що суми ще немає.</p>
          <div className="grid gap-3 sm:grid-cols-2">
            {deal.lines.map((l) => (
              <label key={l.key} className="flex flex-col justify-end text-foreground">
                <span className="mb-1">{l.label}, $</span>
                <input type="number" inputMode="decimal" min="0" step="0.01" value={amounts[l.key]}
                  onChange={(e) => setAmounts({ ...amounts, [l.key]: e.target.value })}
                  className="min-h-11 border border-input rounded-lg px-3 py-2 w-full" />
              </label>
            ))}
          </div>
          <label className="block text-foreground mt-3">
            <span className="block mb-1">Чому відрізняється (без імен, VIN і телефонів)</span>
            <textarea value={comment} onChange={(e) => setComment(e.target.value)} maxLength={COMMENT_MAX} rows={2}
              className="border border-input rounded-lg px-3 py-2 w-full" />
          </label>
          <button type="submit" disabled={busy}
            className="mt-3 min-h-11 bg-primary hover:bg-primary/90 disabled:opacity-60 text-primary-foreground px-4 py-2 rounded-lg font-medium">
            Зберегти витрати
          </button>
        </form>
      )}

      {saved ? (
        <>
          <Comparison deal={deal} />
          {deal.has_calculation && !deal.complete && (
            <p className="text-muted-foreground">Різницю за підсумком видно, коли розрахунок і факт мають ті самі статті («Інше» не враховуємо).</p>
          )}
          {!deal.editable && deal.comment && <p className="text-foreground whitespace-pre-wrap break-words">{deal.comment}</p>}
        </>
      ) : (
        <p className="text-muted-foreground">
          {deal.has_calculation ? 'Фактичні витрати ще не внесені.' : 'Розрахунку немає, але фактичні витрати можна внести.'}
        </p>
      )}
    </div>
  );
}
