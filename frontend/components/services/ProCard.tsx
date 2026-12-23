import Image from 'next/image';
import Link from 'next/link';
import { Wrench } from 'lucide-react';
import { priceFromLabel, type ProCardData } from '@/lib/services';
import { ICON_STROKE } from '@/lib/utils';
import VerifiedMark from './VerifiedMark';

export default function ProCard({ pro }: { pro: ProCardData }) {
  return (
    <Link href={`/services/pro/${pro.id}`} data-testid="pro-card"
      className="flex gap-4 rounded-xl border border-border bg-card p-4 transition hover:border-primary hover:shadow-md">
      <div className="relative size-20 shrink-0 overflow-hidden rounded-lg bg-secondary">
        {pro.cover ? (
          <Image src={pro.cover} alt="" fill sizes="80px" className="object-cover" />
        ) : (
          <Wrench className="m-auto h-full size-7 text-muted-foreground" strokeWidth={ICON_STROKE} aria-hidden="true" />
        )}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="font-medium text-foreground">{pro.display_name}</h2>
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
        {pro.rating_count > 0 && (
          <p className="mt-2 text-sm font-medium text-foreground">★ {pro.rating_avg} ({pro.rating_count})</p>
        )}
      </div>
    </Link>
  );
}
