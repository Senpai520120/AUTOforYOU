import Link from 'next/link';
import Image from 'next/image';
import { isLocalMediaUrl } from '@/lib/media';
import { Listing } from '@/lib/types';
import { listingSlug } from '@/lib/utils';
import Badge from '@/components/ui/Badge';
import LinkPending from '@/components/ui/LinkPending';
import { DEMO_LOT_LABEL, IMPORT_FUEL_LABELS, IMPORT_STATUS_LABELS, damageLabel } from '@/lib/labels';
import { formatNumber } from '@/lib/format';
import { formatLitres } from '@/lib/engine-volume';

const STATUS_VARIANTS: Record<string, 'info' | 'success' | 'default'> = {
  in_transit: 'info', in_stock: 'success', sold: 'default',
};


/** priority — the first image of the page: loaded immediately, without lazy (LCP). */
export default function ListingCard({ listing, priority = false }: { listing: Listing; priority?: boolean }) {
  const v = listing.vehicle_detail;
  const st = { label: IMPORT_STATUS_LABELS[listing.status] ?? listing.status, variant: STATUS_VARIANTS[listing.status] ?? ('default' as const) };
  const primaryImg = v.images.find(i => i.is_primary) ?? v.images[0];
  // Prefer stored media file; fall back to external source_url from lot import
  const imgSrc = primaryImg?.image || primaryImg?.source_url || null;
  const altText = `${v.make} ${v.model} ${v.year}`;

  return (
    <Link href={`/listings/${listingSlug(listing)}`} className="block group rounded-xl">
      <article className="bg-card rounded-xl border border-border overflow-hidden transition-colors group-hover:border-foreground/40">
        {/* Photo */}
        <div className="relative h-48 bg-muted">
          <LinkPending />
          {imgSrc ? (
            <Image
              src={imgSrc}
              alt={altText}
              fill
              {...(priority ? { loading: 'eager', fetchPriority: 'high' } as const : {})}
              className="object-cover"
              sizes="(max-width: 640px) 100vw, (max-width: 1024px) 50vw, 25vw"
              unoptimized={!primaryImg?.image || isLocalMediaUrl(imgSrc)}
            />
          ) : (
            <div className="flex items-center justify-center h-full text-muted-foreground" aria-label="Фото відсутнє">
              <svg className="w-16 h-16" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1} d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z" />
              </svg>
            </div>
          )}
          <div className="absolute top-2 left-2 flex gap-1">
            <Badge variant={st.variant}>{st.label}</Badge>
            {listing.is_demo && <Badge variant="danger">{DEMO_LOT_LABEL}</Badge>}
            {listing.is_express_active && (
              <Badge variant="danger">Терміновий викуп</Badge>
            )}
          </div>
        </div>

        {/* Info */}
        <div className="p-4">
          <h2 className="font-medium text-foreground text-lg group-hover:text-link transition-colors truncate">
            {v.make} {v.model} {v.year}
          </h2>
          <p className="text-xs text-muted-foreground mt-0.5">
            {IMPORT_FUEL_LABELS[v.fuel_type] ?? v.fuel_type} · {formatLitres(v.engine_cc)} л · {formatNumber(v.mileage_km)} км
          </p>
          {v.damage_type && (
            <p className="text-xs text-foreground mt-1 truncate">Пошкодження: {damageLabel(v.damage_type)}</p>
          )}
          {listing.is_demo ? (
            <p className="mt-3 text-sm font-medium text-muted-foreground">Не пропозиція продажу</p>
          ) : (
            <div className="mt-3 flex items-baseline gap-1">
              <span className="text-2xl font-medium text-foreground">
                {formatNumber(listing.price)}
              </span>
              <span className="text-sm font-medium text-link">{listing.currency}</span>
            </div>
          )}
          {listing.source_disclaimer && (
            <p className="mt-2 text-xs text-muted-foreground line-clamp-2">{listing.source_disclaimer}</p>
          )}
        </div>
      </article>
    </Link>
  );
}
