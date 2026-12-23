// Структуровані дані schema.org (задача 9.54): прив'язка чистого ядра (jsonld-core.ts) до налаштувань сайту.
import type { ProDetail } from '@/lib/services';
import type { LandingDetail, Listing, LocalListing, SiteSettings } from '@/lib/types';
import { SITE_NAME, SITE_URL } from '@/lib/site';
import { listingSlug } from '@/lib/utils';
import { ownerTitle, supportContact } from '@/lib/site-settings';
import {
  availabilityForLocal,
  availabilityForLot,
  buildBreadcrumbLd,
  buildCarLd,
  buildFaqLd,
  buildOrganizationLd,
  buildVehicleOfferLd,
  buildWebsiteLd,
  type Crumb,
  type FaqEntry,
  type JsonLd,
} from '@/lib/jsonld-core';

export { jsonLdString } from '@/lib/jsonld-core';
export type { Crumb, FaqEntry, JsonLd };

const SITE = { name: SITE_NAME, url: SITE_URL };

/**
 * Organization: назва бренду з SITE_NAME, реквізити й контакти лише з налаштувань сайту.
 * ЄДРПОУ/ІПН (owner_code) не виводиться ніколи. null (API недоступне) — лише назва й адреса сайту.
 */
export function organizationLd(s: SiteSettings | null): JsonLd {
  return buildOrganizationLd(SITE, {
    legalName: ownerTitle(s),
    telephone: s?.phone,
    email: supportContact(s),
    address: s?.owner_address,
    sameAs: s?.telegram_channel_url,
  });
}

export const websiteLd = (): JsonLd => buildWebsiteLd(SITE);

export const breadcrumbLd = (crumbs: Crumb[]): JsonLd => buildBreadcrumbLd(SITE_URL, crumbs);

/** FAQPage для питань про модель; null — питань немає. */
export const faqLd = (items: FaqEntry[]): JsonLd | null => buildFaqLd(items);

/**
 * Car + Offer for a private listing. null for any status except active/sold (no markup).
 * No VIN (the public serializer has none) and no seller, phone, city or region.
 */
export function localListingLd(l: LocalListing): JsonLd | null {
  return buildVehicleOfferLd({
    url: `${SITE_URL}/local/${l.id}`,
    make: l.make,
    model: l.model,
    year: l.year,
    mileageKm: l.mileage_km,
    engineCc: l.engine_cc,
    fuelType: l.fuel_type,
    images: l.images.map((i) => i.image),
    price: l.price,
    currency: l.currency,
    availability: availabilityForLocal(l.status),
  });
}

/**
 * Car + Offer for a marketplace lot. The VIN is emitted only for retail lots: the API gives it
 * to an anonymous visitor only there (vehicles/views.py). Lot number and photos are never emitted.
 */
export function lotListingLd(l: Listing): JsonLd | null {
  // A demo or unavailable lot is not an offer: no structured data for it.
  if (l.is_demo || l.availability !== 'active') return null;
  const v = l.vehicle_detail;
  return buildVehicleOfferLd({
    url: `${SITE_URL}/listings/${listingSlug(l)}`,
    make: v.make,
    model: v.model,
    year: v.year,
    mileageKm: v.mileage_km,
    engineCc: v.engine_cc,
    fuelType: v.fuel_type,
    vin: l.channel === 'retail' ? v.vin : null,
    price: l.price,
    currency: l.currency,
    availability: availabilityForLot(l.status),
  });
}

/**
 * A company (СТО) is a LocalBusiness with its name; a private master or ФОП is a person, so only services in a city:
 * no name, address or phone of a person in structured data (task 12 rule).
 */
export function proLd(p: ProDetail): JsonLd {
  const url = `${SITE_URL}/services/pro/${p.id}`;
  const areaServed = p.city_name || undefined;
  const serviceType = p.services.map((s) => s.category_name);
  if (p.kind !== 'sto') return { '@context': 'https://schema.org', '@type': 'Service', url, serviceType, areaServed };
  return {
    '@context': 'https://schema.org',
    '@type': 'LocalBusiness',
    url,
    name: p.display_name,
    address: { '@type': 'PostalAddress', addressLocality: areaServed, streetAddress: p.address || undefined, addressCountry: 'UA' },
    knowsAbout: serviceType,
  };
}

/** Car for a model landing; the estimate is marked up only once the rates are no longer demo. */
export const landingCarLd = (p: LandingDetail): JsonLd =>
  buildCarLd({
    url: `${SITE_URL}/prigon/${p.slug}`,
    make: p.make,
    model: p.model,
    year: p.year_from,
    yearTo: p.year_to,
    engineCc: p.engine_cc,
    fuelType: p.fuel_type,
    estimateUsd: p.calculation.is_demo ? undefined : p.calculation.total_usd_full,
  });
