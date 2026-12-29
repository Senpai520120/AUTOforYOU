'use client';

import { useState, ViewTransition } from 'react';
import { listingPhotoTransition } from '@/lib/view-transitions';
import Link from 'next/link';
import Image from 'next/image';
import { isLocalMediaUrl } from '@/lib/media';
import { LocalListing } from '@/lib/types';
import ChannelBadge from '@/components/local/ChannelBadge';
import LinkPending from '@/components/ui/LinkPending';
import PartnerBadge from '@/components/dealers/PartnerBadge';
import ImportOriginBadge from '@/components/ImportOriginBadge';
import { formatLitres } from '@/lib/engine-volume';
import PriceDropBadge from '@/components/local/PriceDropBadge';
import { accidentLabel, customsLabel, FUEL_LABELS, TRANSMISSION_LABELS, VERIFIED_DEALER_LABEL } from '@/lib/labels';
import { daysAgo, formatNumber, formatUsd } from '@/lib/format';
import { Gauge, Fuel, Settings2, MapPin } from 'lucide-react';
import { Card } from '@/components/shadcn/card';
import { ICON_STROKE } from '@/lib/utils';

const PLACEHOLDER_SVG =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='280' viewBox='0 0 400 280'%3E%3Crect width='400' height='280' fill='%23e2e8f0'/%3E%3Ctext x='50%25' y='50%25' dominant-baseline='middle' text-anchor='middle' font-size='14' fill='%23475569'%3EФото відсутнє%3C/text%3E%3C/svg%3E";

/** priority — the first image of the page: loaded immediately, without lazy (LCP). */
export default function LocalListingCard({ listing, priority = false }: { listing: LocalListing; priority?: boolean }) {
  const primary = listing.images.find((i) => i.is_primary) ?? listing.images[0];
  // 8.4: in the list — a thumbnail; the original only on the listing page.
  const original = primary?.thumbnail || primary?.image || primary?.source_url || PLACEHOLDER_SVG;
  // 10.3: placeholder via state. A direct replacement of currentTarget.src was reset by a React re-render →
  // request loop.
  // We store exactly the address that failed: when the photo changes (different src) the placeholder resets.
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const imgSrc = failedSrc === original ? PLACEHOLDER_SVG : original;

  const price = formatNumber(listing.price);
  const isTop = listing.promoted_until && new Date(listing.promoted_until) > new Date();

  // «Без ДТП» is left to the listing page: on a card only what warns or reassures at a glance.
  const badges = [customsLabel(listing.customs_cleared), listing.accident ? accidentLabel(true) : ''].filter(Boolean);

  const meta = [
    { key: 'fuel', Icon: Fuel, text: FUEL_LABELS[listing.fuel_type] ?? listing.fuel_type },
    { key: 'tr', Icon: Settings2, text: TRANSMISSION_LABELS[listing.transmission] ?? listing.transmission },
    { key: 'km', Icon: Gauge, text: `${formatNumber(listing.mileage_km)} км` },
  ];

  return (
    <article className="h-full">
      {/* One link per card: the title stretches over the whole card (after:inset-0), the channel badge sits above it. */}
      <Card className={`group relative h-full gap-0 overflow-hidden py-0 shadow-none transition-colors hover:border-foreground/40 has-[a[data-card-link]:focus-visible]:outline-2 has-[a[data-card-link]:focus-visible]:outline-offset-2 has-[a[data-card-link]:focus-visible]:outline-ring ${isTop ? 'border-foreground/40' : ''}`}>
        <ViewTransition name={listingPhotoTransition(listing.id)} share="listing-photo" default="none">
        <div className="relative block aspect-[4/3] bg-muted">
          <Image
            src={imgSrc}
            alt={`${listing.make} ${listing.model} ${listing.year}`}
            fill
            {...(priority ? { loading: 'eager', fetchPriority: 'high' } as const : {})}
            className="object-cover"
            sizes="(max-width: 640px) 100vw, (max-width: 1024px) 50vw, 33vw"
            unoptimized={isLocalMediaUrl(imgSrc)}
            onError={() => setFailedSrc(original)}
          />
          {isTop && (
            <span className="absolute top-2 left-2 rounded-sm bg-accent px-2 py-0.5 text-xs font-medium text-accent-foreground">
              ТОП
            </span>
          )}
        </div>
        </ViewTransition>
        <div className="flex flex-1 flex-col p-4 pt-3">
          {(listing.source_channel || listing.seller_type === 'dealer' || listing.seller_is_partner) && (
            <div className="mb-2 flex flex-wrap items-center gap-1.5">
              <ChannelBadge channel={listing.source_channel} />
              {listing.seller_is_partner && <PartnerBadge />}
              {listing.seller_type === 'dealer' && (
                <span data-testid="verified-dealer" className="inline-block rounded-sm bg-link/10 px-1.5 py-0.5 text-xs font-medium text-link">
                  ✓ {VERIFIED_DEALER_LABEL}
                </span>
              )}
            </div>
          )}
          {/* No prefetch in lists: every card would spend the nginx page limit (9.75). */}
          <Link href={`/local/${listing.id}`} prefetch={false} data-card-link
            className="after:absolute after:inset-0 after:content-[''] focus-visible:outline-none">
            <h2 className="text-base font-medium leading-snug text-foreground transition-colors group-hover:text-link">
              {listing.make} {listing.model} {listing.year}
            </h2>
            <LinkPending />
          </Link>
          <div className="mt-2 flex items-baseline gap-x-2 flex-wrap">
            <span className="text-2xl font-medium tabular-nums text-foreground">
              {price} {listing.currency}
            </span>
            {/* 10.24: a reference in $ at the rate at the time of saving; for USD we do not duplicate. */}
            {listing.currency !== 'USD' && listing.price_usd && (
              <span data-testid="price-usd" className="text-sm tabular-nums text-muted-foreground">
                ≈ {formatUsd(listing.price_usd, 0)}
              </span>
            )}
            {listing.price_type === 'negotiable' && (
              <span className="text-xs font-normal text-muted-foreground">торг</span>
            )}
            {listing.price_reduced && <PriceDropBadge />}
          </div>
          <ul className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-sm tabular-nums text-muted-foreground">
            {meta.map(({ key, Icon, text }) => (
              <li key={key} className="inline-flex items-center gap-1">
                <Icon className="size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
                {key === 'fuel' && listing.engine_cc ? `${text}, ${formatLitres(listing.engine_cc)} л` : text}
              </li>
            ))}
          </ul>
          {(badges.length > 0 || listing.import_origin) && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {listing.import_origin && <ImportOriginBadge origin={listing.import_origin} />}
              {badges.map((text) => (
                <span key={text} className="rounded-sm border border-border px-1.5 py-0.5 text-xs text-foreground">{text}</span>
              ))}
            </div>
          )}
          {listing.published_at && (
            <p className="mt-auto pt-3 text-xs text-muted-foreground">Опубліковано {daysAgo(listing.published_at)}</p>
          )}
          <p className="mt-auto inline-flex items-center gap-1 pt-3 text-xs text-muted-foreground">
            <MapPin className="size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
            {listing.city_name}, {listing.region_name}
          </p>
          {listing.distance_km != null && (
            // «від: » keeps the name in its dictionary form: names are not declined in the data
            <p className="mt-1 text-xs tabular-nums text-muted-foreground">≈ {listing.distance_km} км від: {listing.distance_from}</p>
          )}
        </div>
      </Card>
    </article>
  );
}
