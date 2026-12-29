'use client';
import { useState } from 'react';
import { brokerLeadsApi } from '@/api/leads';
import { formatDateTime } from '@/lib/format';
import type { LeadToolProps } from './lead-tools';

/** Same as LEAD_NOTE_MAX_LENGTH on the server. */
const NOTE_MAX = 1000;

export default function LeadNotes({ lead, busy, act }: LeadToolProps) {
  const [text, setText] = useState('');

  return (
    <div className="text-sm">
      <form method="post" onSubmit={async (e) => {
        e.preventDefault();
        if (await act(() => brokerLeadsApi.addNote(lead.id, text.trim()))) setText('');
      }}>
        <label className="block text-foreground mb-2">
          <span className="block mb-1">Нова нотатка (клієнт її не бачить)</span>
          <textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={NOTE_MAX} rows={3}
            className="border border-input rounded-lg px-3 py-2 w-full" />
        </label>
        <button type="submit" disabled={busy || !text.trim()}
          className="min-h-11 bg-primary hover:bg-primary/90 disabled:opacity-60 text-primary-foreground px-4 py-1.5 rounded-lg font-medium">
          Додати нотатку
        </button>
      </form>
      {lead.notes.length > 0 && (
        <ol data-testid="lead-notes" className="mt-4 space-y-2">
          {lead.notes.map((n) => (
            <li key={n.id} className="border-l-2 border-border pl-3">
              <p className="text-foreground whitespace-pre-wrap break-words">{n.text}</p>
              <p className="text-xs text-muted-foreground">{formatDateTime(n.created_at)} · {n.author?.name ?? '—'}</p>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
