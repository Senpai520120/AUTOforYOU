import type { ReactNode } from 'react';
import MediaImage from '@/components/ui/MediaImage';
import Link from 'next/link';
import { Wrench } from 'lucide-react';
import { priceFromLabel, type ProCardData } from '@/lib/services';
import { ICON_STROKE } from '@/lib/utils';
import DirectMessageButton from '@/components/messaging/DirectMessageButton';
import JobsDone from './JobsDone';
import SavesCount from './SavesCount';
import VerifiedMark from './VerifiedMark';

/** The whole card leads to the master's page; `actions` are buttons of their own, above that link. */
export default function ProCard({ pro, actions, heading: Heading = 'h2' }: {
  pro: ProCardData; actions?: ReactNode; heading?: 'h2' | 'h3';
}) {
  return (
    <article data-testid="pro-card"
      className="relative rounded-xl border border-border bg-card transition hover:border-primary hover:shadow-md">
      <div className="flex gap-4 p-4">
        <div className="relative size-20 shrink-0 overflow-hidden rounded-lg bg-secondary">
          {pro.cover ? (
            <MediaImage src={pro.cover} alt="" fill sizes="80px" className="object-cover" />
          ) : (
            <Wrench className="m-auto h-full size-7 text-muted-foreground" strokeWidth={ICON_STROKE} aria-hidden="true" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Heading className="font-medium text-foreground">
              <Link href={`/services/pro/${pro.id}`}
                className="outline-none after:absolute after:inset-0 after:rounded-xl focus-visible:after:ring-2 focus-visible:after:ring-ring">
                {pro.display_name}
              </Link>
            </Heading>
            {pro.is_verified && <VerifiedMark />}
          </div>
          <p className="text-sm text-muted-foreground">
            {[pro.city_name, pro.works_on_site && 'виїжджає до клієнта'].filter(Boolean).join(' · ')}
          </p>
          <ul className="mt-2 space-y-0.5 text-sm">
            {pro.services.map(s => (
              <li key={s.category} className="flex flex-wrap justify-between gap-x-3">
                <span className="text-foreground">{s.category_name}</span>
                <span className="text-muted-foreground">{priceFromLabel(s)}</span>
              </li>
            ))}
          </ul>
          <p className="mt-2 flex flex-wrap gap-x-3 text-sm empty:hidden">
            {pro.rating_count > 0 && (
              <span className="font-medium text-foreground">★ {pro.rating_avg} ({pro.rating_count})</span>
            )}
            <SavesCount proId={pro.id} initial={pro.saves_count} />
            <JobsDone pro={pro} />
          </p>
        </div>
      </div>
      {(actions || pro.accepts_messages) && (
        <div className="relative flex flex-wrap items-start justify-end gap-2 px-4 pb-4 empty:hidden">
          {pro.accepts_messages && <DirectMessageButton target={{ master: pro.id }} name={pro.display_name} />}
          {actions}
        </div>
      )}
    </article>
  );
}
