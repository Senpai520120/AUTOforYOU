'use client';

/** 9.19: sends every draft that has photos to moderation, one bounded batch per press. */
import { useState } from 'react';
import { localApi, type SubmitReadyResult } from '@/api/local';
import { Button } from '@/components/shadcn/button';
import { getErrorMessage } from '@/lib/errors';

export default function SubmitReadyDrafts({ onDone }: { onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<SubmitReadyResult | null>(null);
  const [error, setError] = useState('');

  async function submit() {
    setBusy(true);
    setError('');
    try {
      // The next press goes on after the last batch; with nothing left ahead it starts over.
      const data = await localApi.submitReady(result?.remaining ? result.next_after : 0);
      setResult(data);
      onDone();
    } catch (e) {
      setError(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const sent = result?.rows.filter(row => row.status === 'ok').length ?? 0;
  const refused = result?.rows.filter(row => row.status === 'error') ?? [];
  return (
    <div className="mb-4 space-y-2">
      <Button onClick={submit} disabled={busy}>Надіслати всі готові на перевірку</Button>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {result && (
        <div role="status" className="text-sm text-foreground">
          <p>
            {result.rows.length === 0
              ? 'Немає чернеток з фото, готових до перевірки.'
              : `Надіслано: ${sent}. Не надіслано: ${refused.length}. Ще готових: ${result.remaining}.`}
          </p>
          <ul className="list-disc pl-5 text-destructive">
            {refused.map(row => <li key={row.listing_id}>{row.title}: {row.message}</li>)}
          </ul>
        </div>
      )}
    </div>
  );
}
