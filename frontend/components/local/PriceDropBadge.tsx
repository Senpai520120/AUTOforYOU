import { TrendingDown } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

/** 9.7: whether the cut counts is decided by the server (`price_reduced`). */
export default function PriceDropBadge() {
  return (
    <span data-testid="price-drop" className="inline-flex items-center gap-1 self-center rounded-sm bg-success px-1.5 py-0.5 text-xs font-medium text-success-foreground">
      <TrendingDown className="size-3.5 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
      ціну знижено
    </span>
  );
}
