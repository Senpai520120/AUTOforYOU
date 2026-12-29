// 9.51: «rates as of <date>» and «not included» are shared by the calculator and the «Пригон … з США» pages.
// Display only: the date, the staleness flag and the points come from the API (the texts are edited in the
// admin).
import { formatIsoDay } from '@/lib/format';

interface FeesProps {
  checkedOn?: string | null;
  stale?: boolean;
}

/**
 * Date of the reconciliation of auction rates with the auction site; a red mark if the reconciliation is over
 * 90 days old.
 */
export function FeesFreshness({ checkedOn, stale }: FeesProps) {
  if (!checkedOn) return null;
  if (stale) {
    return (
      <p data-testid="fees-stale" role="status"
        className="text-xs text-destructive bg-destructive/10 border border-destructive/30 rounded-md p-2 mt-2">
        Аукціонні збори звірено з сайтом аукціону {formatIsoDay(checkedOn)} — понад 90 днів тому. Фактичні ставки
        могли змінитися: вартість підтвердить брокер.
      </p>
    );
  }
  return (
    <p data-testid="fees-checked" className="text-xs text-muted-foreground mt-2">
      Ставки аукціонних зборів станом на {formatIsoDay(checkedOn)}.
    </p>
  );
}

/**
 * What is not included in the calculation (repair, certification, delivery across Ukraine, the broker's fee).
 */
export function ExclusionsList({ items }: { items?: string[] }) {
  if (!items || items.length === 0) return null;
  return (
    <div className="mt-4" data-testid="calc-exclusions">
      <h3 className="font-medium text-foreground text-sm">Що не входить у розрахунок</h3>
      <ul className="list-disc pl-5 mt-1 text-sm text-muted-foreground">
        {items.map((item) => <li key={item}>{item}</li>)}
      </ul>
    </div>
  );
}
