'use client';
import { useState } from 'react';
import { brokerLeadsApi } from '@/api/leads';
import { formatDateTime, kyivInputValue } from '@/lib/format';
import type { LeadToolProps } from './lead-tools';

const BUTTON = 'min-h-11 border border-link text-link hover:bg-link/10 disabled:opacity-60 px-3 py-1.5 rounded-lg text-sm font-medium';

export default function LeadReminder({ lead, busy, act }: LeadToolProps) {
  const { reminder } = lead;
  const [value, setValue] = useState('');

  return (
    <div className="text-sm space-y-3">
      {reminder ? (
        <p data-testid="lead-reminder" className={reminder.is_due ? 'font-medium text-foreground' : 'text-foreground'}>
          {reminder.is_due ? 'Час зателефонувати: ' : 'Заплановано: '}{formatDateTime(reminder.remind_at)}
        </p>
      ) : (
        <p className="text-muted-foreground">Нагадування не поставлено.</p>
      )}
      <form method="post" className="flex flex-wrap items-end gap-2" onSubmit={async (e) => {
        e.preventDefault();
        if (await act(() => brokerLeadsApi.setReminder(lead.id, value))) setValue('');
      }}>
        <label className="block min-w-0 w-full sm:w-auto text-foreground">
          <span className="block mb-1">Дата й час (за Києвом)</span>
          <input type="datetime-local" required value={value} min={kyivInputValue(new Date())}
            onChange={(e) => setValue(e.target.value)}
            className="min-h-11 w-full min-w-0 border border-input rounded-lg px-3 py-1.5" />
        </label>
        <button type="submit" disabled={busy} className={BUTTON}>{reminder ? 'Перенести' : 'Нагадати'}</button>
      </form>
      {reminder && (
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={busy} onClick={() => act(() => brokerLeadsApi.finishReminder(lead.id))} className={BUTTON}>
            Виконано
          </button>
          <button type="button" disabled={busy} onClick={() => act(() => brokerLeadsApi.cancelReminder(lead.id))} className={BUTTON}>
            Скасувати нагадування
          </button>
        </div>
      )}
    </div>
  );
}
