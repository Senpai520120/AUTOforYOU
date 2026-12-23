import { IMPORT_ORIGIN_BADGES, type ImportOrigin } from '@/lib/labels';

/** 4.11 / 9.65: where the car was brought from is the seller's statement - the badge promises no verification. */
export default function ImportOriginBadge({ origin }: { origin: ImportOrigin }) {
  return (
    <span data-testid="origin-badge" className="inline-block rounded-sm bg-link/10 px-1.5 py-0.5 text-xs font-medium text-link">
      {IMPORT_ORIGIN_BADGES[origin]}
    </span>
  );
}
