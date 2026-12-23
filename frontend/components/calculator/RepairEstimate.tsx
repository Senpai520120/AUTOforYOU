import type { RepairRange } from '@/lib/types';
import { formatUsd } from '@/lib/format';

/** 9.60: the repair range stands apart from the «під ключ» total and is never added to it. */
export default function RepairEstimate({ repair, ownLabel = 'Ваша оцінка' }: {
  repair?: RepairRange | null;
  /** How to name the author's own figures to a reader who is not the author. */
  ownLabel?: string;
}) {
  if (!repair) return null;
  return (
    <div className="mt-4 rounded-lg border border-border p-4" data-testid="calc-repair">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-sm font-medium text-foreground">Ремонт, орієнтовно</span>
        <span className="text-lg font-medium tabular-nums text-foreground" data-testid="calc-repair-range">
          {formatUsd(repair.min_usd)} – {formatUsd(repair.max_usd)}
        </span>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        {repair.source === 'user' ? ownLabel : `Пошкодження: ${repair.damage_type}`}. У суму «під ключ» не входить.
      </p>
    </div>
  );
}
