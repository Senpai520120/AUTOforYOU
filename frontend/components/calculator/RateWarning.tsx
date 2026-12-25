import { TriangleAlert } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

interface Props {
  /** Fields of a calculation answer: the API says whether the rate is old and words the note itself. */
  calculation: { exchange_rate_date?: string; exchange_rate_stale?: boolean; exchange_rate_warning?: string | null };
}

export default function RateWarning({ calculation: c }: Props) {
  if (!c.exchange_rate_stale || !c.exchange_rate_warning) return null;
  return (
    <p data-testid="rate-stale" role="status"
      className="mt-2 flex items-start gap-2 rounded-md border border-warning bg-warning/15 p-2 text-xs text-foreground">
      <TriangleAlert className="size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
      {c.exchange_rate_warning}
    </p>
  );
}
