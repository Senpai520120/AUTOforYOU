'use client';
import { useCallback, useEffect, useState } from 'react';
import { servicesApi } from '@/api/services';
import { FIELD_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import ErrorState from '@/components/ui/ErrorState';
import LoadMore from '@/components/ui/LoadMore';
import LoadingState from '@/components/ui/LoadingState';
import { getErrorMessage } from '@/lib/errors';
import { formatDate } from '@/lib/format';
import { REPORT_REASONS, type ProReview } from '@/lib/services';
import { useSignedInAction } from '@/lib/use-signed-in-action';
import { usePaginatedList } from '@/lib/usePaginatedList';

export default function ReviewList({ proId }: { proId: number }) {
  const fetchPage = useCallback((page: number) => servicesApi.reviews(proId, page), [proId]);
  const list = usePaginatedList<ProReview>(fetchPage);
  const { items, busy, error, load } = list;

  useEffect(() => { load(); }, [load]);

  if (busy) return <LoadingState />;
  if (error) return <ErrorState error={error} onRetry={load} />;
  if (items.length === 0) return <p className="text-sm text-muted-foreground">Відгуків поки немає.</p>;

  return (
    <>
      <ul className="space-y-3">
        {items.map(review => (
          <li key={review.id} data-testid="pro-review" className="space-y-1 rounded-xl border border-border bg-card p-4 text-sm">
            <p className="font-medium text-foreground">{review.author_name} · ★ {review.score}</p>
            <p className="text-xs text-muted-foreground">
              {review.category_name} · {formatDate(review.created_at)} · якість {review.quality}, ввічливість{' '}
              {review.politeness}, пунктуальність {review.punctuality}
            </p>
            {review.text && <p className="whitespace-pre-line text-foreground">{review.text}</p>}
            {review.reply && (
              <p className="whitespace-pre-line rounded-lg bg-secondary p-2">Відповідь майстра: {review.reply}</p>
            )}
            <ReportReview reviewId={review.id} />
          </li>
        ))}
      </ul>
      <LoadMore list={list} />
    </>
  );
}

function ReportReview({ reviewId }: { reviewId: number }) {
  const signedIn = useSignedInAction({ returnHere: true });
  const [open, setOpen] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState('');

  if (sent) return <p role="status" className="text-xs text-muted-foreground">Скаргу надіслано.</p>;
  if (!open) {
    return (
      <button type="button" onClick={() => signedIn(() => setOpen(true))}
        className="text-xs text-muted-foreground underline hover:text-destructive">
        Поскаржитися
      </button>
    );
  }

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const reason = String(new FormData(event.currentTarget).get('reason'));
    setError('');
    try {
      await servicesApi.reportReview(reviewId, reason);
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
