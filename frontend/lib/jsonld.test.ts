import { describe, expect, it } from 'vitest';
import * as core from './jsonld-core';
import { articleLd, breadcrumbLd, dealerLd, faqLd, itemListLd, landingCarLd, localListingLd, lotListingLd, organizationLd, proLd, websiteLd } from './jsonld';

const S = 'http://localhost:3000';
const SITE = { name: 'AUTOforYOU', url: S };
const C = 'https://schema.org';
/** Only the fields a test is about; the types ask for whole answers of the API. */
const of = <T>(fields: object) => fields as T;

it('text of the admin cannot close the script tag', () => {
  const data = { name: '</script><b>&\u2028\u2029' };
  const json = core.jsonLdString(data);
  expect(json).not.toMatch(/[<>&\u2028\u2029]/);
  expect(JSON.parse(json)).toEqual(data);
});

describe('the company', () => {
  it('empty fields are left out', () => {
    expect(organizationLd(null)).toEqual({ '@context': C, '@type': 'Organization', ...SITE });
    expect(core.buildOrganizationLd(SITE, { legalName: ' ', sameAs: 'javascript:alert(1)' })).toEqual({ '@context': C, '@type': 'Organization', ...SITE });
    expect(core.buildOrganizationLd(SITE)).toEqual({ '@context': C, '@type': 'Organization', ...SITE });
  });
  it('contacts of the settings, the tax number never', () => {
    const ld = organizationLd(of({
      owner_legal_form: 'fop', owner_legal_name: 'Тест', owner_code: '1234567890', phone: ' +380671234567 ', support_email: 's@x.test',
      owner_address: 'Київ', telegram_channel_url: 'https://t.me/x',
    }));
    expect(ld).toEqual({
      '@context': C, '@type': 'Organization', ...SITE, legalName: 'ФОП Тест', telephone: '+380671234567', email: 's@x.test',
      address: { '@type': 'PostalAddress', streetAddress: 'Київ' }, sameAs: ['https://t.me/x'],
    });
    expect(JSON.stringify(ld)).not.toContain('1234567890');
  });
  it('the site', () => expect(websiteLd()).toEqual({ '@context': C, '@type': 'WebSite', ...SITE, inLanguage: 'uk' }));
});

describe('lists', () => {
  it('crumbs are numbered without gaps', () => {
    expect(breadcrumbLd([{ name: ' Головна ', path: '/' }, { name: ' ', path: '/x' }, { name: 'Авто', path: 'ua' }])).toEqual({
      '@context': C, '@type': 'BreadcrumbList', itemListElement: [
        { '@type': 'ListItem', position: 1, name: 'Головна', item: `${S}/` }, { '@type': 'ListItem', position: 2, name: 'Авто', item: `${S}/ua` }],
    });
  });
  it('a list of pages, nothing for an empty one', () => {
    expect(itemListLd([])).toBeNull();
    expect(itemListLd([{ name: 'BMW ', path: '/a' }, { name: 'Audi', path: '/b' }])).toEqual({
      '@context': C, '@type': 'ItemList', itemListElement: [
        { '@type': 'ListItem', position: 1, name: 'BMW', url: `${S}/a` }, { '@type': 'ListItem', position: 2, name: 'Audi', url: `${S}/b` }],
    });
  });
  it('questions need an answer', () => {
    expect(faqLd([{ question: 'a', answer: ' ' }, { question: '', answer: 'b' }])).toBeNull();
    expect(faqLd([{ question: ' a ', answer: ' b ' }, { question: 'c', answer: '' }])).toEqual({
      '@context': C, '@type': 'FAQPage', mainEntity: [{ '@type': 'Question', name: 'a', acceptedAnswer: { '@type': 'Answer', text: 'b' } }],
    });
  });
});

it('an article: the site is the author, an edit before publishing does not count', () => {
  const post = { slug: 'a', title: ' T ', summary: 'S', published_at: '2026-12-10T00:00:00Z', updated_at: '2026-12-01T00:00:00Z', cover: 'https://cdn.example/1.jpg' };
  const publisher = { '@type': 'Organization', ...SITE };
  const url = `${S}/blog/a`;
  expect(articleLd(of(post))).toEqual({
    '@context': C, '@type': 'Article', headline: 'T', description: 'S', datePublished: post.published_at, dateModified: post.published_at, url,
    mainEntityOfPage: url, inLanguage: 'uk', author: publisher, publisher, image: ['https://cdn.example/1.jpg'],
  });
  const edited = articleLd(of({ ...post, updated_at: '2026-12-11T00:00:00Z', cover: null }));
  expect(edited.dateModified).toBe('2026-12-11T00:00:00Z');
  expect(edited).not.toHaveProperty('image');
});

describe('a car', () => {
  const FULL: core.VehicleOfferInput = {
    url: `${S}/x`, make: ' BMW ', model: 'X5', year: 2020, mileageKm: 0, engineCc: 2000, fuelType: 'petrol', vin: '1hgcm82633a004352',
    images: ['https://cdn.example/1.jpg', 'http://cdn.example/2.jpg', 'data:x', null, undefined, ''], price: '10000.00', currency: 'usd', availability: 'InStock',
  };
  it('all fields', () => {
    expect(core.buildVehicleOfferLd(FULL)).toEqual({
      '@context': C, '@type': 'Car', name: 'BMW X5 2020', url: `${S}/x`, brand: { '@type': 'Brand', name: 'BMW' }, model: 'X5', vehicleModelDate: '2020',
      mileageFromOdometer: { '@type': 'QuantitativeValue', value: 0, unitCode: 'KMT' },
      vehicleEngine: { '@type': 'EngineSpecification', engineDisplacement: { '@type': 'QuantitativeValue', value: 2000, unitCode: 'CMQ' } },
      fuelType: 'petrol', image: ['https://cdn.example/1.jpg', 'http://cdn.example/2.jpg'], vehicleIdentificationNumber: '1HGCM82633A004352',
      offers: { '@type': 'Offer', price: '10000.00', priceCurrency: 'USD', availability: `${C}/InStock`, url: `${S}/x` },
    });
  });
  it('unknown and wrong values are left out', () => {
    const bare = { '@context': C, '@type': 'Car', name: '', url: 'u', offers: { '@type': 'Offer', price: '1', priceCurrency: 'UAH', availability: `${C}/InStock`, url: 'u' } };
    const base = { url: 'u', make: '', model: '', price: '1', currency: 'UAH', availability: 'InStock' as const };
    expect(core.buildVehicleOfferLd(base)).toEqual(bare);
    for (const wrong of [{ year: 0 }, { year: 2020.5 }, { mileageKm: -1 }, { mileageKm: Infinity }, { engineCc: 0 }, { engineCc: NaN }, { images: [] }, { vin: '1HGCM82633A00435' }, { vin: 'IHGCM82633A004352' }, { vin: '1HGCM82633A0043521' }]) {
      expect(core.buildVehicleOfferLd({ ...base, ...wrong }), JSON.stringify(wrong)).toEqual(bare);
    }
  });
  it.each([{ availability: null }, { price: '10 000' }, { price: '' }, { price: '-1' }, { price: '1.' }, { currency: 'PLN' }])('is not an offer with %j', (wrong) =>
    expect(core.buildVehicleOfferLd({ ...FULL, ...wrong })).toBeNull());
  it('which ads are offers', () => {
    expect(['in_stock', 'in_transit', 'sold', 'draft'].map(core.availabilityForLot)).toEqual(['InStock', 'PreOrder', 'OutOfStock', null]);
    expect(['active', 'sold', 'pending', 'rejected', 'expired'].map(core.availabilityForLocal)).toEqual(['InStock', 'OutOfStock', null, null, null]);
  });
  it('an estimate of an import is not an offer to sell', () => {
    const car = { url: 'u', make: 'BMW', model: 'X5' };
    const estimate = core.buildCarLd({ ...car, year: 2020, estimateUsd: '15000.00' });
    expect(estimate).toMatchObject({ vehicleModelDate: '2020', offers: { '@type': 'Offer', price: '15000.00', priceCurrency: 'USD', url: 'u', description: 'Орієнтовна вартість пригону під ключ, не є офертою.' } });
    expect(estimate.offers).not.toHaveProperty('availability');
    for (const price of [undefined, '', 'abc']) expect(core.buildCarLd({ ...car, estimateUsd: price })).not.toHaveProperty('offers');
    expect(core.buildCarLd({ ...car, year: 2020, yearTo: 2020 })).toHaveProperty('vehicleModelDate', '2020');
    expect(core.buildCarLd({ ...car, year: 2020, yearTo: 2022 })).not.toHaveProperty('vehicleModelDate');
    expect(core.buildCarLd({ ...car, yearTo: 2022 })).not.toHaveProperty('vehicleModelDate');
  });
});

describe('pages of the site', () => {
  const AD = { id: 5, make: 'BMW', model: 'X5', year: 2020, mileage_km: 10, engine_cc: 2000, fuel_type: 'petrol', price: '100', currency: 'USD', status: 'active',
    images: [{ image: 'https://cdn.example/1.jpg' }], contact_phone: '+380671234567', city: 'Львів', vin: '1HGCM82633A004352' };
  it('a private ad: no phone, city or VIN', () => {
    const ld = localListingLd(of(AD))!;
    expect(ld).toMatchObject({ url: `${S}/local/5`, name: 'BMW X5 2020', fuelType: 'petrol', image: ['https://cdn.example/1.jpg'], offers: { price: '100', availability: `${C}/InStock` },
      mileageFromOdometer: { value: 10 }, vehicleEngine: { engineDisplacement: { value: 2000 } } });
    expect(JSON.stringify(ld)).not.toMatch(/380671234567|Львів|1HGCM/);
    expect(localListingLd(of({ ...AD, status: 'pending' }))).toBeNull();
  });
  it('a lot: the VIN only where everybody sees it, no demo', () => {
    const lot = { id: 7, is_demo: false, availability: 'active', channel: 'retail', status: 'in_stock', price: '100', currency: 'USD',
      vehicle_detail: { make: 'BMW', model: 'X5', year: 2020, mileage_km: 10, engine_cc: 2000, fuel_type: 'petrol', vin: '1HGCM82633A004352' } };
    expect(lotListingLd(of(lot))).toMatchObject({ url: `${S}/listings/7-bmw-x5-2020`, vehicleIdentificationNumber: '1HGCM82633A004352', name: 'BMW X5 2020', fuelType: 'petrol',
      mileageFromOdometer: { value: 10 }, vehicleEngine: { engineDisplacement: { value: 2000 } }, offers: { price: '100', priceCurrency: 'USD' } });
    expect(lotListingLd(of({ ...lot, channel: 'wholesale' }))).not.toHaveProperty('vehicleIdentificationNumber');
    expect(lotListingLd(of({ ...lot, is_demo: true }))).toBeNull();
    expect(lotListingLd(of({ ...lot, availability: 'removed' }))).toBeNull();
  });
  it('a master who is a person has no name in the markup', () => {
    const pro = { id: 3, kind: 'private', display_name: 'Тест Тестович', address: 'вул. Тестова', city_name: 'Львів', services: [{ category_name: 'Ремонт' }] };
    const person = { '@context': C, '@type': 'Service', url: `${S}/services/pro/3`, serviceType: ['Ремонт'], areaServed: 'Львів' };
    expect(proLd(of(pro))).toEqual(person);
    expect(proLd(of({ ...pro, kind: 'fop' }))).toEqual(person);
    expect(proLd(of({ ...pro, kind: 'sto' }))).toEqual({
      '@context': C, '@type': 'LocalBusiness', url: `${S}/services/pro/3`, name: 'Тест Тестович', knowsAbout: ['Ремонт'],
      address: { '@type': 'PostalAddress', addressLocality: 'Львів', streetAddress: 'вул. Тестова', addressCountry: 'UA' },
    });
    expect(proLd(of({ ...pro, city_name: '' })).areaServed).toBeUndefined();
    expect(proLd(of({ ...pro, kind: 'sto', address: '' })).address).toMatchObject({ streetAddress: undefined });
  });
  it('a dealer', () => {
    expect(dealerLd(of({ name: 'Салон', city_name: 'Львів', address: 'вул. Тестова' }))).toEqual({
      '@context': C, '@type': 'AutoDealer', name: 'Салон', address: { '@type': 'PostalAddress', addressLocality: 'Львів', streetAddress: 'вул. Тестова', addressCountry: 'UA' },
    });
    expect(dealerLd(of({ name: 'Салон', city_name: '', address: '' })).address).toEqual({ '@type': 'PostalAddress', addressCountry: 'UA' });
  });
  it('a model: the price only of real rates', () => {
    const page = { slug: 'bmw-x5', make: 'BMW', model: 'X5', year_from: 2020, year_to: 2020, engine_cc: 2000, fuel_type: 'petrol', calculation: { is_demo: false, total_usd_full: '15000.00' } };
    expect(landingCarLd(of(page))).toMatchObject({ url: `${S}/prigon/bmw-x5`, name: 'BMW X5 2020', vehicleModelDate: '2020', fuelType: 'petrol', offers: { price: '15000.00' }, vehicleEngine: { engineDisplacement: { value: 2000 } } });
    expect(landingCarLd(of({ ...page, year_to: 2022 }))).toHaveProperty('name', 'BMW X5');
    expect(landingCarLd(of({ ...page, calculation: { ...page.calculation, is_demo: true } }))).not.toHaveProperty('offers');
  });
});
