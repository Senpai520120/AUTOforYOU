import MediaImage from '@/components/ui/MediaImage';
import type { ReactNode } from 'react';
import { formatNumber } from '@/lib/format';
import type { WorkCard } from '@/lib/services';

const SIDES = [['before', 'before_thumbnail', 'До'], ['after', 'after_thumbnail', 'Після']] as const;

/** «До/після» pairs: the public page and the master's own editor show them the same way. */
export default function WorkCards({ works, actions }: {
  works: WorkCard[];
  actions?: (work: WorkCard, index: number) => ReactNode;
}) {
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      {works.map((work, index) => (
        <li key={work.id} data-testid="work-card" className="space-y-2 rounded-xl border border-border bg-card p-3">
          <div className="grid grid-cols-2 gap-2">
            {SIDES.map(([full, thumbnail, label]) => (
              <figure key={full}>
                <a href={work[full]} target="_blank" rel="noopener"
                  className="relative block aspect-square overflow-hidden rounded-lg bg-secondary">
                  <MediaImage src={work[thumbnail]} alt={`${label}: ${work.text}`} fill
                    sizes="(min-width: 640px) 180px, 50vw" className="object-cover" />
                </a>
                <figcaption className="mt-1 text-xs text-muted-foreground">{label}</figcaption>
              </figure>
            ))}
          </div>
          <p className="whitespace-pre-line break-words text-sm text-foreground">{work.text}</p>
          {work.price_uah && <p className="text-sm font-medium text-foreground">{formatNumber(work.price_uah)} грн</p>}
          {actions?.(work, index)}
        </li>
      ))}
    </ul>
  );
}
