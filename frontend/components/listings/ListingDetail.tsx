'use client';
import { useState } from 'react';
import Image from 'next/image';
import { isLocalMediaUrl } from '@/lib/media';
import Link from 'next/link';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import { Listing } from '@/lib/types';
import Badge from '@/components/ui/Badge';
import WriteSellerButton from '@/components/messaging/WriteSellerButton';
import HeartButton from '@/components/favorites/HeartButton';
import LeadForm from '@/components/leads/LeadForm';
import RecallsBlock from '@/components/listings/RecallsBlock';
import SafetyRating from '@/components/listings/SafetyRating';
import { useC2C } from '@/components/c2c/C2CProvider';
import { AVAILABILITY_LABELS, DEMO_LOT_NOTE, IMPORT_FUEL_LABELS, IMPORT_STATUS_LABELS, HOME_LABEL, LOTS_LABEL, damageLabel } from '@/lib/labels';
import { formatDate, formatNumber } from '@/lib/format';
import { formatLitres } from '@/lib/engine-volume';


export default function ListingDetail({ listing }: { listing: Listing }) {
  const v = listing.vehicle_detail;
  const imgs = v.images;
  const [imgIdx, setImgIdx] = useState(0);
  const [leadOpen, setLeadOpen] = useState(false);
  // Chat closed → only «Залишити заявку» (contact about the lot goes through the broker).
  const chatOpen = useC2C().social;

  const currentImg = imgs[imgIdx];
  const imgSrc = currentImg?.image || currentImg?.source_url || null;

  return (
    <div>
      <Breadcrumbs crumbs={[
        { name: HOME_LABEL, path: '/' },
        { name: LOTS_LABEL, path: '/listings' },
        { name: `${v.make} ${v.model} ${v.year}`, path: `/listings/${listing.id}` },
      ]} />

      <div className="mt-4 grid grid-cols-1 lg:grid-cols-2 gap-8">
        {/* Gallery */}
        <div>
          <div className="relative h-80 bg-muted rounded-xl overflow-hidden">
            {imgSrc ? (
              <Image
                src={imgSrc}
                alt={`${v.make} ${v.model} ${v.year} — фото`}
                fill
                className="object-cover"
                sizes="(max-width: 1024px) 100vw, 50vw"
                priority
                unoptimized={!currentImg?.image || isLocalMediaUrl(imgSrc)}
              />
            ) : (
              <div className="flex items-center justify-center h-full text-muted-foreground" aria-label="Фото відсутнє">
                <svg className="w-24 h-24" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1} d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z" />
                </svg>
              </div>
            )}
          </div>
          {imgs.length > 1 && (
            <div className="flex gap-2 mt-3 flex-wrap" role="group" aria-label="Галерея фото">
              {imgs.map((img, i) => {
                const src = img.image || img.source_url || null;
                return (
                  <button
                    key={img.id}
                    onClick={() => setImgIdx(i)}
                    aria-label={`Фото ${i + 1}`}
                    aria-current={i === imgIdx}
                    className={`relative w-16 h-16 rounded-lg overflow-hidden border-2 transition-colors focus:outline-none focus:ring-2 focus:ring-ring ${
                      i === imgIdx ? 'border-ring' : 'border-transparent'
                    }`}
                  >
                    {src && (
                      <Image src={src} alt={`Фото ${i + 1}`} fill className="object-cover" sizes="64px" unoptimized={!img.image || isLocalMediaUrl(src)} />
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Info */}
        <div>
          <div className="flex items-start gap-3 flex-wrap">
            <h1 className="text-2xl font-medium text-foreground">{v.make} {v.model} {v.year}</h1>
            {listing.is_express_active && <Badge variant="danger">Терміновий викуп</Badge>}
          </div>
          {listing.availability !== 'active' && (
            <p role="status" className="mt-3 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 font-medium text-destructive">
              {AVAILABILITY_LABELS[listing.availability]}
            </p>
          )}
          {listing.is_demo ? (
            <p role="note" className="mt-3 rounded-lg border border-border bg-muted px-3 py-2 text-sm text-foreground">
              {DEMO_LOT_NOTE}
            </p>
          ) : (
            <p className="text-3xl font-medium text-foreground mt-2">
              {formatNumber(listing.price)} {listing.currency}
            </p>
          )}
          {listing.source_title && listing.last_seen_at && (
            <p className="mt-1 text-xs text-muted-foreground">
              Джерело: {listing.source_title}. Перевірено {formatDate(listing.last_seen_at)}, дані орієнтовні.
            </p>
          )}

          {listing.source_disclaimer && (
            <p className="mt-2 text-xs text-muted-foreground whitespace-pre-wrap">{listing.source_disclaimer}</p>
          )}

          <dl className="mt-5 grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
            {[
              ['VIN', v.vin],
              ['Паливо', IMPORT_FUEL_LABELS[v.fuel_type] ?? v.fuel_type],
              ['Двигун', `${formatLitres(v.engine_cc)} л (${v.engine_cc} см³)`],
              ['Пробіг', `${formatNumber(v.mileage_km)} км`],
              ['Аукціон', v.source_auction.toUpperCase()],
              ['Лот', v.lot_number],
              ['Пошкодження', damageLabel(v.damage_type ?? '')],
              ['Статус', IMPORT_STATUS_LABELS[listing.status] ?? listing.status],
            ].filter(([, val]) => val).map(([label, val]) => (
              <div key={label}>
                <dt className="text-xs text-muted-foreground font-medium uppercase">{label}</dt>
                <dd className="mt-0.5 text-foreground">{val}</dd>
              </div>
            ))}
          </dl>

          {listing.repair_description && (
            <div className="mt-5 bg-muted border border-border rounded-lg p-4">
              <p className="text-xs font-medium text-muted-foreground uppercase mb-1">Опис ремонту</p>
              <p className="text-sm text-foreground whitespace-pre-wrap">{listing.repair_description}</p>
            </div>
          )}

          <div className="mt-6 flex flex-col gap-3">
            {listing.availability === 'active' && !listing.is_demo ? (
              <>
                <Link
                  href={calculatorHref(listing.id, v)}
                  className="bg-primary hover:bg-primary/90 focus:outline-none focus:ring-2 focus:ring-ring text-primary-foreground font-medium px-6 py-2.5 rounded-lg transition-colors text-sm text-center"
                >
                  Порахувати вартість
                </Link>
                <button type="button" onClick={() => setLeadOpen(true)} aria-expanded={leadOpen}
                  className="border border-link text-link hover:bg-link/10 focus:outline-none focus:ring-2 focus:ring-ring font-medium px-6 py-2.5 rounded-lg transition-colors text-sm">
                  Залишити заявку
                </button>
                {leadOpen && (
                  <LeadForm source="listing" listingId={listing.id}
                    vehicleLabel={`${v.make} ${v.model} ${v.year}`} onNew={() => setLeadOpen(false)} newLabel="Закрити" />
                )}
                {chatOpen && <WriteSellerButton listingType="imported" listingId={listing.id} />}
              </>
            ) : (
              <Link href="/calculator" className="inline-flex min-h-11 items-center justify-center font-medium text-link underline underline-offset-4">
                Порахувати вартість іншого авто
              </Link>
            )}
            <div className="flex justify-center">
              <HeartButton listingType="imported" listingId={listing.id} />
            </div>
          </div>
        </div>
      </div>

      <SafetyRating make={v.make} model={v.model} year={v.year} />
      <RecallsBlock make={v.make} model={v.model} year={v.year} />
    </div>
  );
}

// 09-Q3: the lot has no auction price — only the car parameters and the lot id go to the calculator.
function calculatorHref(listingId: number, v: { engine_cc: number | null; fuel_type: string; year: number; source_auction: string }): string {
  const q = new URLSearchParams({ fuel_type: v.fuel_type, year: String(v.year), listing: String(listingId) });
  if (v.engine_cc) q.set('engine_cc', String(v.engine_cc));
  if (v.source_auction === 'copart' || v.source_auction === 'iaai') q.set('auction', v.source_auction);
  return `/calculator?${q.toString()}`;
}
