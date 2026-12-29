'use client';
import { useState } from 'react';
import { servicesApi } from '@/api/services';
import { FIELD_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import { getErrorMessage } from '@/lib/errors';
import { REPORT_REASONS } from '@/lib/services';

/** A master's complaint about a request of the feed; one per master, so `reported` comes from the server. */
export default function ReportRequest({ requestId, reported }: { requestId: number; reported: boolean }) {
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState(reported);
  const [error, setError] = useState('');

  if (sent) return <p role="status" className="text-xs text-muted-foreground">Скаргу надіслано.</p>;
  if (!open) {
    return (
      <button type="button" onClick={() => setOpen(true)}
        className="min-h-11 text-xs text-muted-foreground underline hover:text-destructive">
        Поскаржитися на заявку
      </button>
    );
  }

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const reason = String(new FormData(event.currentTarget).get('reason'));
    setError('');
    try {
      await servicesApi.reportOpenRequest(requestId, reason);
      setSent(true);
    } catch (e) {
      setError(getErrorMessage(e));
    }
  };

  return (
    <form method="post" onSubmit={submit} className="flex flex-wrap items-center gap-2">
      <select name="reason" aria-label="Причина скарги" className={`${FIELD_CLASS} !w-auto`}>
        {REPORT_REASONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select>
      <Button type="submit" size="sm" variant="outline">Надіслати скаргу</Button>
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
    </form>
  );
}
