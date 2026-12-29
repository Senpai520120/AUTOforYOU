// The core of building schema.org markup (task 9.54): pure functions without the site's imports,
// so that they can be checked without a browser (e2e/seo.spec.ts). The name, site address and details are
// passed as parameters.

export type JsonLd = Record<string, unknown>;

const CONTEXT = 'https://schema.org';

/**
 * JSON for insertion into `<script type="application/ld+json">`.
 *
 * Text from the admin (name, address) must not close the tag: `<`, `>`, `&` and the line separators
 * U+2028/2029 are replaced by \uXXXX. JSON.parse returns the original string unchanged.
 */
export function jsonLdString(data: JsonLd): string {
  return JSON.stringify(data)
    .replace(/</g, '\\u003c')
    .replace(/>/g, '\\u003e')
    .replace(/&/g, '\\u0026')
    .split(String.fromCharCode(0x2028)).join('\\u2028')
    .split(String.fromCharCode(0x2029)).join('\\u2029');
}

const clean = (v: string | null | undefined) => (typeof v === 'string' ? v.trim() : '');

/** Only http(s) links: anything else (javascript:, empty) does not get into sameAs. */
function httpUrl(v: string | null | undefined): string {
  const s = clean(v);
  try {
    const u = new URL(s);
    return u.protocol === 'https:' || u.protocol === 'http:' ? s : '';
  } catch {
    return '';
  }
}

export interface SiteIdentity {
  name: string;
  /** The site address without a trailing slash. */
  url: string;
}

/** Details and contacts from the site settings; any field may be empty. */
export interface OrgFields {
  legalName?: string;
  telephone?: string;
  email?: string;
  address?: string;
  sameAs?: string;
}

/** Organization: empty values are not output to the markup. */
export function buildOrganizationLd(site: SiteIdentity, f: OrgFields = {}): JsonLd {
  const legalName = clean(f.legalName);
  const telephone = clean(f.telephone);
  const email = clean(f.email);
  const address = clean(f.address);
  const sameAs = httpUrl(f.sameAs);
  return {
    '@context': CONTEXT,
    '@type': 'Organization',
    name: site.name,
    url: site.url,
    ...(legalName ? { legalName } : {}),
    ...(telephone ? { telephone } : {}),
    ...(email ? { email } : {}),
    ...(address ? { address: { '@type': 'PostalAddress', streetAddress: address } } : {}),
    ...(sameAs ? { sameAs: [sameAs] } : {}),
  };
}

export function buildWebsiteLd(site: SiteIdentity): JsonLd {
  return { '@context': CONTEXT, '@type': 'WebSite', name: site.name, url: site.url, inLanguage: 'uk' };
}

export interface Crumb {
  name: string;
  /** The site path without query ('/', '/prigon'). */
  path: string;
}

/**
 * BreadcrumbList: positions from 1 without gaps, the addresses are absolute. Crumbs with an empty name are
 * discarded.
 */
export function buildBreadcrumbLd(siteUrl: string, crumbs: Crumb[]): JsonLd {
  const items = crumbs.filter((c) => clean(c.name));
  return {
    '@context': CONTEXT,
    '@type': 'BreadcrumbList',
    itemListElement: items.map((c, i) => ({
      '@type': 'ListItem',
      position: i + 1,
      name: clean(c.name),
      item: `${siteUrl}${c.path.startsWith('/') ? c.path : `/${c.path}`}`,
    })),
  };
}

/** ItemList of pages of the site, positions from 1; null for an empty list. */
export function buildItemListLd(siteUrl: string, items: Crumb[]): JsonLd | null {
  if (!items.length) return null;
  return {
    '@context': CONTEXT,
    '@type': 'ItemList',
    itemListElement: items.map((item, i) => ({
      '@type': 'ListItem',
      position: i + 1,
      name: clean(item.name),
      url: `${siteUrl}${item.path}`,
    })),
  };
}

export interface ArticleInput {
  url: string;
  headline: string;
  description: string;
  datePublished: string;
  dateModified: string;
  image?: string | null;
}

/** Article whose publisher and author is the site: no person is ever named. */
export function buildArticleLd(site: SiteIdentity, a: ArticleInput): JsonLd {
  const image = httpUrl(a.image);
  const publisher = { '@type': 'Organization', name: site.name, url: site.url };
  return {
    '@context': CONTEXT,
    '@type': 'Article',
    headline: clean(a.headline),
    description: clean(a.description),
    datePublished: a.datePublished,
    dateModified: a.dateModified,
    url: a.url,
    mainEntityOfPage: a.url,
    inLanguage: 'uk',
    author: publisher,
    publisher,
    ...(image ? { image: [image] } : {}),
  };
}

export interface FaqEntry {
  question: string;
  answer: string;
}

/**
 * FAQPage: only entries with a non-empty question and answer; without entries — null (the markup is not
 * output).
 */
export function buildFaqLd(items: FaqEntry[]): JsonLd | null {
  const valid = items.filter((i) => clean(i.question) && clean(i.answer));
  if (!valid.length) return null;
  return {
    '@context': CONTEXT,
    '@type': 'FAQPage',
    mainEntity: valid.map((i) => ({
      '@type': 'Question',
      name: clean(i.question),
      acceptedAnswer: { '@type': 'Answer', text: clean(i.answer) },
    })),
  };
}

// ─── Car / Offer (task 12.1) ─────────────────────────────────────────────────
// Type choice: `Car` (a Vehicle subtype) because every listed item is a passenger car; the
// `Offer` is nested under `offers`. Availability mapping (decided by owner, 2026-12):
//   lot:   in_stock -> InStock, in_transit -> PreOrder, sold -> OutOfStock
//   local: active -> InStock, sold -> OutOfStock; any other status -> no markup at all.
// No personal data is accepted by these builders: there is simply no input field for seller,
// phone, city, region or lot number.

export type Availability = 'InStock' | 'OutOfStock' | 'PreOrder';

const LOT_AVAILABILITY: Record<string, Availability> = {
  in_stock: 'InStock',
  in_transit: 'PreOrder',
  sold: 'OutOfStock',
};
const LOCAL_AVAILABILITY: Record<string, Availability> = { active: 'InStock', sold: 'OutOfStock' };

/** Availability for a marketplace lot; null for an unknown status (markup is not emitted). */
export const availabilityForLot = (status: string): Availability | null => LOT_AVAILABILITY[status] ?? null;

/** Availability for a private (local) listing; null for draft/pending/rejected/expired/hidden. */
export const availabilityForLocal = (status: string): Availability | null => LOCAL_AVAILABILITY[status] ?? null;

const VIN_RE = /^[A-HJ-NPR-Z0-9]{17}$/;
const PRICE_RE = /^\d+(\.\d+)?$/;
const CURRENCIES = ['USD', 'UAH', 'EUR'];

export interface CarInput {
  /** Absolute page URL. */
  url: string;
  make: string;
  model: string;
  /** Single model year. */
  year?: number | null;
  /** Odometer in kilometres (the API field is `mileage_km`; the unit is always KMT). */
  mileageKm?: number | null;
  engineCc?: number | null;
  fuelType?: string | null;
  /** Public image URLs only; non-http(s) values are dropped. */
  images?: (string | null | undefined)[];
  /**
   * VIN. The caller decides whether it is public (retail lot, anonymous API response);
   * the builder only drops values that are not a valid 17-character VIN.
   */
  vin?: string | null;
}

export interface VehicleOfferInput extends CarInput {
  /** Decimal string from the API, passed through as is (no Number()/float arithmetic). */
  price: string;
  currency: string;
  availability: Availability | null;
}

function carFields(i: CarInput): JsonLd {
  const make = clean(i.make);
  const model = clean(i.model);
  const hasYear = typeof i.year === 'number' && Number.isInteger(i.year) && i.year > 0;
  const hasMileage = typeof i.mileageKm === 'number' && Number.isFinite(i.mileageKm) && i.mileageKm >= 0;
  const hasEngine = typeof i.engineCc === 'number' && Number.isFinite(i.engineCc) && i.engineCc > 0;
  const fuel = clean(i.fuelType);
  const vin = clean(i.vin).toUpperCase();
  const images = (i.images ?? []).map(httpUrl).filter(Boolean);
  return {
    '@type': 'Car',
    name: [make, model, hasYear ? String(i.year) : ''].filter(Boolean).join(' '),
    url: i.url,
    ...(make ? { brand: { '@type': 'Brand', name: make } } : {}),
    ...(model ? { model } : {}),
    ...(hasYear ? { vehicleModelDate: String(i.year) } : {}),
    ...(hasMileage
      ? { mileageFromOdometer: { '@type': 'QuantitativeValue', value: i.mileageKm, unitCode: 'KMT' } }
      : {}),
    ...(hasEngine
      ? {
          vehicleEngine: {
            '@type': 'EngineSpecification',
            engineDisplacement: { '@type': 'QuantitativeValue', value: i.engineCc, unitCode: 'CMQ' },
          },
        }
      : {}),
    ...(fuel ? { fuelType: fuel } : {}),
    ...(images.length ? { image: images } : {}),
    ...(VIN_RE.test(vin) ? { vehicleIdentificationNumber: vin } : {}),
  };
}

/**
 * Car with a nested Offer. Returns null (no markup) when availability is unknown, the price is
 * not a plain Decimal string or the currency is not USD/UAH/EUR.
 */
export function buildVehicleOfferLd(i: VehicleOfferInput): JsonLd | null {
  const price = clean(i.price);
  const currency = clean(i.currency).toUpperCase();
  if (!i.availability || !PRICE_RE.test(price) || !CURRENCIES.includes(currency)) return null;
  return {
    '@context': CONTEXT,
    ...carFields(i),
    offers: {
      '@type': 'Offer',
      price,
      priceCurrency: currency,
      availability: `https://schema.org/${i.availability}`,
      url: i.url,
    },
  };
}

/**
 * Car for a model landing. The price is an estimate of an import, not a car in stock: the Offer says so and
 * has no availability; without `estimateUsd` there is no Offer (demo rates must not reach agents as a price).
 * Model year is emitted only when the range collapses to a single year.
 */
export function buildCarLd(i: CarInput & { yearTo?: number | null; estimateUsd?: string }): JsonLd {
  const single = i.year != null && (i.yearTo == null || i.yearTo === i.year) ? i.year : null;
  const price = clean(i.estimateUsd);
  return {
    '@context': CONTEXT,
    ...carFields({ ...i, year: single }),
    ...(PRICE_RE.test(price) ? {
      offers: {
        '@type': 'Offer', price, priceCurrency: 'USD', url: i.url,
        description: 'Орієнтовна вартість пригону під ключ, не є офертою.',
      },
    } : {}),
  };
}
