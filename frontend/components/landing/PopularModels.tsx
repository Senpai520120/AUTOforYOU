import Link from 'next/link';
import { ArrowRight } from 'lucide-react';
import MetricClickZone from '@/components/home/MetricClickZone';
import type { ClientMetricKey } from '@/lib/metrics';
import type { LandingListItem } from '@/lib/types';
import { ICON_STROKE } from '@/lib/utils';

interface Props {
  models: LandingListItem[] | null;
  /** How many models to show (POPULAR_LANDINGS_LIMIT from lib/landings.ts). Without a limit — all of them. */
  limit?: number;
  /** The «Усі моделі» link to /prigon (on the home page). */
  showAll?: boolean;
  /** Section heading. */
  title?: string;
  /**
   * data-testid of the section; the heading id comes from it too (the page may have only one block with this
   * testId).
   */
  testId?: string;
  /** Counter for clicks on the links of this block (home page, 13.1). */
  metric?: ClientMetricKey;
}

/**
 * «Популярні моделі»: the block shared by the home page and /how-it-works. An empty list or null — render
 * nothing.
 */
export default function PopularModels({ models, limit, showAll = false, title = 'Популярні моделі', testId = 'popular-models', metric }: Props) {
  if (!models || models.length === 0) return null;
  const shown = limit ? models.slice(0, limit) : models;
  const titleId = `${testId}-title`;
  const links = (
    <>
      <ul className="flex flex-wrap gap-2">
        {shown.map(m => (
          <li key={m.slug}>
            <Link href={`/prigon/${m.slug}`} prefetch={false} data-testid="popular-model"
              className="inline-flex min-h-10 items-center rounded-md border border-border bg-card px-3 text-sm text-foreground transition-colors hover:border-foreground/40">
              {m.make} {m.model}
            </Link>
          </li>
        ))}
      </ul>
      {showAll && (
        <p className="mt-4 text-sm">
          <Link href="/prigon" data-testid="popular-models-all"
            className="inline-flex items-center gap-1 font-medium text-link underline underline-offset-4 hover:text-link/80">
            Усі моделі
            <ArrowRight className="size-4" strokeWidth={ICON_STROKE} aria-hidden="true" />
          </Link>
        </p>
      )}
    </>
  );
  return (
    <section className="mt-10" data-testid={testId} aria-labelledby={titleId}>
      <h2 id={titleId} className="mb-4 text-xl font-medium text-foreground">{title}</h2>
      {metric ? <MetricClickZone metric={metric}>{links}</MetricClickZone> : links}
    </section>
  );
}
