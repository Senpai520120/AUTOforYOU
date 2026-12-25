'use client';
import { useEffect, useState } from 'react';
import { brokerLeadsApi } from '@/api/leads';
import { formatDateTime } from '@/lib/format';
import type { BrokerStaffRef } from '@/lib/types';
import type { LeadToolProps } from './lead-tools';
import { getErrorMessage } from '@/lib/errors';

const BUTTON = 'min-h-11 border border-link text-link hover:bg-link/10 disabled:opacity-60 px-3 py-1.5 rounded-lg text-sm font-medium';

const who = (ref: BrokerStaffRef | null) => ref?.name ?? 'без відповідального';

export default function LeadAssignment({ lead, busy, act }: LeadToolProps) {
  const [brokers, setBrokers] = useState<BrokerStaffRef[]>([]);
  const [chosen, setChosen] = useState('');

  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);

  // Without the list the rest of the card works; there is only nobody to hand over to.
  useEffect(() => {
    let alive = true;
    brokerLeadsApi.staff()
      .then((d) => { if (alive) setBrokers(d); })
      .catch((err) => { if (alive) setLoadError(getErrorMessage(err)); });
    return () => { alive = false; };
  }, [attempt]);

  const retry = () => {
    setLoadError('');
    setAttempt((n) => n + 1);
  };

  const others = brokers.filter((b) => b.id !== lead.assigned_to?.id);
  const assign = async (assignee: number | null) => {
    if (await act(() => brokerLeadsApi.assign(lead.id, assignee))) setChosen('');
  };

  return (
    <div className="mb-4 space-y-3">
      <div className="flex flex-wrap items-end gap-2">
        <label className="block min-w-0 w-full sm:w-auto text-sm text-foreground">
          <span className="block mb-1">Передати брокеру</span>
          <select value={chosen} onChange={(e) => setChosen(e.target.value)} disabled={busy}
            className="min-h-11 w-full min-w-0 border border-input rounded-lg px-3 py-1.5">
            <option value="">Оберіть брокера</option>
            {others.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
        </label>
        <button type="button" disabled={busy || !chosen} onClick={() => assign(Number(chosen))} className={BUTTON}>
          Передати
        </button>
        {lead.assigned_to && (
          <button type="button" disabled={busy} onClick={() => assign(null)} className={BUTTON}>
            Зняти відповідального
          </button>
        )}
      </div>
      {loadError && (
        <div className="flex flex-wrap items-center gap-2">
          <p role="alert" className="text-sm text-destructive">Не вдалося завантажити список брокерів. {loadError}</p>
          <button type="button" onClick={retry} className={BUTTON}>Повторити</button>
        </div>
      )}
      {lead.assignments.length > 0 && (
        <ol data-testid="lead-assignments" className="space-y-1 text-xs text-muted-foreground">
          {lead.assignments.map((a) => (
            <li key={a.id} className="break-words">
              {formatDateTime(a.created_at)} · {who(a.from_user)} → {who(a.to_user)} ({a.by?.name ?? 'система'})
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
