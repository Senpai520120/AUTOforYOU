'use client';
import { useSavedMasters } from './SavedMastersProvider';

/** «Зберегли: N», hidden at zero. `initial` is what the page was rendered with. */
export default function SavesCount({ proId, initial }: { proId: number; initial: number }) {
  const count = useSavedMasters()?.state(proId)?.saves_count ?? initial;
  if (count === 0) return null;
  return <span data-testid="saves-count" className="text-muted-foreground">Зберегли: {count}</span>;
}
