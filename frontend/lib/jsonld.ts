// Structured data schema.org (task 9.54): binding of the pure core (jsonld-core.ts) to the site settings.
import type { ProDetail } from '@/lib/services';
import type { BlogArticle, LandingDetail, Listing, LocalListing, PublicDealer, SiteSettings } from '@/lib/types';
import { SITE_NAME, SITE_URL } from '@/lib/site';
import { listingSlug } from '@/lib/utils';
import { ownerTitle, supportContact } from '@/lib/site-settings';
import {
  availabilityForLocal,
  availabilityForLot,
  buildArticleLd,
  buildBreadcrumbLd,
  buildCarLd,
  buildFaqLd,
  buildItemListLd,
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
 * Organization: the brand name from SITE_NAME, the details and contacts only from the site settings.
 * The company or tax code (owner_code) is never output. null (API unavailable) — only the name and the site address.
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

export const articleLd = (p: BlogArticle): JsonLd =>
  buildArticleLd(SITE, {
    url: `${SITE_URL}/blog/${p.slug}`,
    headline: p.title,
    description: p.summary,
    // An article scheduled ahead was last edited before it appeared.
    datePublished: p.published_at,
    dateModified: Date.parse(p.updated_at) > Date.parse(p.published_at) ? p.updated_at : p.published_at,
    image: p.cover,
  });

export const websiteLd = (): JsonLd => buildWebsiteLd(SITE);

export const breadcrumbLd = (crumbs: Crumb[]): JsonLd => buildBreadcrumbLd(SITE_URL, crumbs);

/** ItemList of public pages (name and path only). */
export const itemListLd = (items: Crumb[]): JsonLd | null => buildItemListLd(SITE_URL, items);

/** FAQPage for questions about a model; null — there are no questions. */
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
 * A company (car service) is a LocalBusiness with its name; a private master or a sole proprietor (ФОП) is a
 * person,
 * so only services in a city: no name, address or phone of a person in structured data (task 12 rule).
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

/** A dealer page (9.21): the name and where the salon is, nothing about a person. */
export const dealerLd = (d: PublicDealer): JsonLd => ({
  '@context': 'https://schema.org',
  '@type': 'AutoDealer',
  name: d.name,
  address: {
    '@type': 'PostalAddress', addressLocality: d.city_name || undefined, streetAddress: d.address || undefined,
    addressCountry: 'UA',
  },
});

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
