import { describe, expect, it } from 'vitest';
import { canonicalParams, carName, decodeParams, getHub, hubFilters, hubHeading, hubPath, hubText, hubTitle, type Hub } from './hubs';
import { mockFetch } from './testing/api';
import { plain } from './testing/text';

const MAKE = { id: 1, slug: 'toyota', name: 'Toyota' };
const MODEL = { id: 2, slug: 'camry', name: 'Camry' };
const CITY = { id: 3, slug: 'lviv', name: 'Львів', region: 4, region_slug: 'lvivska', region_name: 'Львівська область' };
const hub = (fields: Partial<Hub> = {}): Hub => ({
  make: MAKE, model: null, city: null, count: 3, indexable: true, price_usd_min: null, price_usd_max: null, year_min: null, year_max: null,
  models: [], cities: [], ...fields,
});

it('addresses, there and back', () => {
  expect(hubPath(canonicalParams(hub()))).toBe('/ua/cars/toyota');
  expect(hubPath(canonicalParams(hub({ model: MODEL })))).toBe('/ua/cars/toyota/camry');
  expect(hubPath(canonicalParams(hub({ city: CITY })))).toBe('/ua/cities/lvivska/lviv/toyota');
  expect(hubPath({ make: 'a/b', model: 'c d' })).toBe('/ua/cars/a%2Fb/c%20d');
  expect(hubPath({ make: 'a/b', region: 'r/1', city: 'c/1' })).toBe('/ua/cities/r%2F1/c%2F1/a%2Fb');
  expect(hubPath({ make: 'a', city: 'c' })).toBe('/ua/cars/a');
  expect(hubPath({ make: 'a', region: 'c' })).toBe('/ua/cars/a');
  expect(decodeParams({ make: '%D0%97%D0%90%D0%97', model: '%E0%A4%A' })).toEqual({ make: 'ЗАЗ', model: '%E0%A4%A' });
});

describe('texts made of the figures', () => {
  it('names', () => {
    expect([carName(hub()), carName(hub({ model: MODEL }))]).toEqual(['Toyota', 'Toyota Camry']);
    expect(hubHeading(hub({ model: MODEL }))).toBe('Купити Toyota Camry в Україні');
    expect(hubTitle(hub())).toBe('Купити Toyota в Україні');
    expect(hubHeading(hub({ city: CITY }))).toBe('Авто Toyota: Львів');
    expect(hubTitle(hub({ city: CITY }))).toBe('Авто Toyota: Львів, Львівська область');
    expect(hubTitle(hub({ city: { ...CITY, name: 'Київ', region_name: 'Київ' } }))).toBe('Авто Toyota: Київ');
  });
  it('sentences', () => {
    expect(hubText(hub({ count: 0, year_min: 2010, year_max: 2011 }))).toBe('Toyota: активних оголошень зараз немає.');
    expect(hubText(hub({ city: CITY }))).toBe('Toyota, Львів, Львівська область: активних оголошень у каталозі — 3.');
    expect(plain(hubText(hub({ model: MODEL, year_min: 2010, year_max: 2020, price_usd_min: '5000.00', price_usd_max: '20000.40' }))))
      .toBe('Toyota Camry: активних оголошень у каталозі — 3. Роки випуску: 2010–2020. Ціни: орієнтовно $5 000–$20 000 (долари США).');
    expect(plain(hubText(hub({ year_min: 2010, year_max: 2010, price_usd_min: '5000', price_usd_max: '5000' }))))
      .toBe('Toyota: активних оголошень у каталозі — 3. Рік випуску: 2010. Ціни: орієнтовно $5 000 (долари США).');
  });
  it('half a range is not shown', () => {
    const bare = hubText(hub());
    for (const half of [{ year_min: 2010 }, { year_max: 2010 }, { price_usd_min: '1' }, { price_usd_max: '1' }]) expect(hubText(hub(half))).toBe(bare);
  });
});

it('the catalogue is asked for the same ads', () => {
  expect(hubFilters(hub())).toBe('make_id=1');
  expect(hubFilters(hub({ model: MODEL }))).toBe('make_id=1&model_id=2');
  expect(hubFilters(hub({ city: CITY }))).toBe('make_id=1&region=4&city=3');
});

it('the request and its failures', async () => {
  const fetch = mockFetch(() => ({ body: hub() }));
  expect(await getHub({ make: 'toyota', model: undefined, city: '' })).toEqual({ status: 'ok', hub: hub() });
  expect(fetch.mock.calls[0][0]).toBe('http://localhost:8000/api/v1/local/hub/?make=toyota');
  expect(fetch.mock.calls[0][1]).toMatchObject({ next: { revalidate: 60 }, headers: {}, signal: expect.any(AbortSignal) });
  for (const [reply, status] of [[{ status: 404, body: {} }, 'notfound'], [{ status: 400, body: {} }, 'notfound'], [{ status: 500, body: {} }, 'error'], [new Error('down'), 'error']] as const) {
    mockFetch(() => reply);
    expect(await getHub({ make: 'x' })).toEqual({ status });
  }
});
