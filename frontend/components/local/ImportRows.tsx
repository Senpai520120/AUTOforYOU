import type { ImportRow } from '@/api/local';

const ROW_STATUS: Record<ImportRow['status'], { label: string; cls: string }> = {
  ok: { label: 'Без помилок', cls: 'bg-success/10 text-success' },
  duplicate: { label: 'Вже є', cls: 'bg-warning/15 text-foreground' },
  error: { label: 'Є помилки', cls: 'bg-destructive/10 text-destructive' },
};

/** Rows of a CSV file with what is wrong in them; `row: null` — an ad whose row is gone from the file. */
export default function ImportRows({ rows }: { rows: (Omit<ImportRow, 'row' | 'listing_id'> & { row: number | null })[] }) {
  return (
    <ul className="space-y-2">
      {rows.map((row, index) => (
        <li key={row.row ?? `gone-${index}`} data-testid="import-row" className="rounded-lg border border-border bg-card p-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            {row.row !== null && <span className="text-muted-foreground">Рядок {row.row}</span>}
            <span className="min-w-0 break-words font-medium text-foreground">{row.title || 'Без назви'}</span>
            <span className={`rounded-sm px-2 py-0.5 text-xs font-medium ${ROW_STATUS[row.status].cls}`}>
              {ROW_STATUS[row.status].label}
            </span>
          </div>
          {row.errors.length > 0 && (
            <ul className="mt-2 space-y-1 text-foreground">
              {row.errors.map(error => (
                <li key={error.column} className="break-words">
                  {error.column && <code className="mr-1 text-muted-foreground">{error.column}:</code>}
                  {error.message}
                </li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ul>
  );
}
