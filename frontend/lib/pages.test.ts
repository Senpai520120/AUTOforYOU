/** What the server pages ask the API for, and what they show when it fails. */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { LandingListItem } from './types';
import { mockFetch, type Reply } from './testing/api';

vi.mock('next/navigation', () => ({ notFound: () => { throw new Error('NOT_FOUND'); } }));

const API = 'http://localhost:8000';
const DOWN = new Error('down');
/** Answers by the address without the host; anything not listed is 404. */
const api = (answers: Record<string, Reply>) => mockFetch((url) => answers[url.replace(API, '')] ?? { status: 404, body: {} });
const settings = (body: object) => ({ '/api/v1/site-settings/': { body } });

beforeEach(() => { vi.resetModules(); });

describe('site settings', () => {
  it('a module is open only when its own switch is on', async () => {
    const { isModuleEnabled } = await import('./site-settings');
    api(settings({ lots_enabled: true, b2b_enabled: 'yes' }));
    expect([await isModuleEnabled('lots'), await isModuleEnabled('b2b'), await isModuleEnabled('services')]).toEqual([true, false, false]);
    api({ '/api/v1/site-settings/': DOWN });
    expect(await isModuleEnabled('lots')).toBe(false);
  });

  it('a closed page is 404, a page without settings is an error, an open one passes', async () => {
    const { requireModule } = await import('./site-settings');
    const { requireC2C } = await import('./c2c');
    api(settings({ lots_enabled: true, c2c_enabled: true }));
    await expect(requireModule('lots')).resolves.toBeUndefined();
    await expect(requireC2C()).resolves.toBeUndefined();
    api(settings({}));
    await expect(requireModule('lots')).rejects.toThrow('NOT_FOUND');
    await expect(requireC2C()).rejects.toThrow('NOT_FOUND');
    api({ '/api/v1/site-settings/': DOWN });
    await expect(requireModule('lots')).rejects.toThrow('The API did not answer');
    await expect(requireC2C()).rejects.toThrow('The API did not answer');
  });

  it('switches of the private ads', async () => {
    const { getC2CFlags, isC2CEnabled } = await import('./c2c');
    const closed = { enabled: false, postingEnabled: false, paymentsEnabled: false, social: false };
    api(settings({ c2c_enabled: false, c2c_public_posting_enabled: true, payments_enabled: true }));
    expect(await getC2CFlags()).toEqual(closed);
    expect(await isC2CEnabled()).toBe(false);
    api({ '/api/v1/site-settings/': DOWN });
    expect(await getC2CFlags()).toEqual(closed);
    api(settings({ c2c_enabled: true }));
    expect(await getC2CFlags()).toEqual({ ...closed, enabled: true });
    api(settings({ c2c_enabled: true, payments_enabled: true }));
    expect(await getC2CFlags()).toEqual({ ...closed, enabled: true, paymentsEnabled: true });
    api(settings({ c2c_enabled: true, c2c_public_posting_enabled: true }));
    expect(await getC2CFlags()).toEqual({ ...closed, enabled: true, postingEnabled: true, social: true });
  });

  it('owner, contacts and the partner', async () => {
    const s = await import('./site-settings');
    const of = (fields: object) => fields as Parameters<typeof s.ownerTitle>[0];
    expect(s.ownerTitle(null)).toBe('');
    expect(s.ownerTitle(of({ owner_legal_form: 'fop', owner_legal_name: '' }))).toBe('');
    expect(s.ownerTitle(of({ owner_legal_form: 'fop', owner_legal_name: 'Тест Т. Т.' }))).toBe('ФОП Тест Т. Т.');
    expect(s.ownerTitle(of({ owner_legal_form: 'tov', owner_legal_name: '«Тест»' }))).toBe('ТОВ «Тест»');
    for (const form of ['other', 'unknown']) expect(s.ownerTitle(of({ owner_legal_form: form, owner_legal_name: 'Тест' }))).toBe('Тест');
    const both = of({ privacy_email: 'p@x.test', support_email: 's@x.test' });
    expect([s.privacyContact(both), s.supportContact(both)]).toEqual(['p@x.test', 's@x.test']);
    expect(s.privacyContact(of({ support_email: 's@x.test' }))).toBe('s@x.test');
    expect(s.supportContact(of({ privacy_email: 'p@x.test' }))).toBe('p@x.test');
    expect([s.privacyContact(null), s.supportContact(null), s.privacyContact(of({})), s.supportContact(of({}))]).toEqual(['', '', '', '']);
    expect(s.partnerPhrase(' Тест ')).toBe('Послугу пригону надає партнер Тест, а не AUTOforYOU');
    for (const none of [undefined, null, '  ']) expect(s.partnerPhrase(none)).toBe('Послугу пригону надає партнер, а не AUTOforYOU');
    expect(s.directMastersOpen(of({ direct_messages_enabled: true, services_enabled: true }))).toBe(true);
    expect(s.directMastersOpen(of({ direct_messages_enabled: true }))).toBe(false);
    expect(s.directMastersOpen(of({ services_enabled: true }))).toBe(false);
    expect(s.directMastersOpen(null)).toBe(false);
  });

  it('the page about us exists only with a text', async () => {
    const { getAbout } = await import('./about');
    api(settings({ about_text: ' Про нас ' }));
    expect(await getAbout()).toBe('Про нас');
    api(settings({ about_text: '  ' }));
    expect(await getAbout()).toBeNull();
    api(settings({}));
    expect(await getAbout()).toBeNull();
    api({ '/api/v1/site-settings/': DOWN });
    expect(await getAbout()).toBeNull();
  });

  it('a note next to the totals stays until the tariffs are verified', async () => {
    const { getDemoNote, getPromotionTariffs, getSiteConfig, DEMO_NOTE_FALLBACK } = await import('./site-config');
    const rates = (body: object) => api({ '/api/v1/pricing/rates/': { body } });
    rates({ is_demo: true, demo_banner: { text: ' Тестові тарифи ' } });
    expect(await getDemoNote()).toBe('Тестові тарифи');
    for (const banner of [{ text: ' ' }, {}, undefined]) {
      rates({ is_demo: true, demo_banner: banner });
      expect(await getDemoNote()).toBe(DEMO_NOTE_FALLBACK);
    }
    rates({ is_demo: false, demo_banner: { text: 'Тестові тарифи' } });
    expect(await getDemoNote()).toBeNull();
    api({ '/api/v1/pricing/rates/': DOWN });
    expect(await getDemoNote()).toBeNull();
    api({ '/api/v1/local/tariffs/': { body: [{ id: 1 }] }, ...settings({ a: 1 }) });
    expect(await getPromotionTariffs()).toEqual([{ id: 1 }]);
    api({});
    expect(await getPromotionTariffs()).toBeNull();
    for (const reply of [DOWN, { status: 500, body: {} }]) {
      api({ '/api/v1/local/tariffs/': reply });
      expect(await getPromotionTariffs()).toBeUndefined();
    }
    api(settings({ a: 1 }));
    expect(await getSiteConfig()).toEqual({ a: 1 });
  });
});

describe('published texts', () => {
  const C = '/api/v1/content';
  it('how it works', async () => {
    const { getHowItWorks, isHowItWorksPublished } = await import('./content');
    api({ [`${C}/how-it-works/`]: { body: { published: true } } });
    expect(await getHowItWorks()).toEqual({ published: true });
    expect(await isHowItWorksPublished()).toBe(true);
    api({ [`${C}/how-it-works/`]: { body: { published: false } } });
    expect(await isHowItWorksPublished()).toBe(false);
    api({ [`${C}/how-it-works/`]: DOWN });
    expect(await isHowItWorksPublished()).toBe(false);
  });

  it.each([['findArticle', 'getArticle', `${C}/articles/customs/`, null], ['findPrices', 'getPrices', `${C}/prices/`, []], ['findCases', 'getCases', `${C}/cases/`, []]] as const)(
    '%s throws when the API is down, %s only hides the link', async (find, get, path, none) => {
      const content = await import('./content') as unknown as Record<string, (slug?: string) => Promise<unknown>>;
      api({ [path]: { body: { results: [{ id: 1 }] } } });
      const full = find === 'findArticle' ? { results: [{ id: 1 }] } : [{ id: 1 }];
      expect(await content[find]('customs')).toEqual(full);
      if (find === 'findArticle') expect(await content[get]('customs')).toEqual(full);
      else expect(await content[get]()).toEqual(full);
      api({});
      expect(await content[find]('customs')).toEqual(none);
      api({ [path]: DOWN });
      await expect(content[find]('customs')).rejects.toThrow('The API did not answer');
      expect(await content[get]('customs')).toEqual(none);
    });

  it('the blog', async () => {
    const { findBlogPost, hasBlogPosts } = await import('./content');
    api({ [`${C}/blog/`]: { body: { count: 1 } } });
    expect(await hasBlogPosts()).toBe(true);
    api({ [`${C}/blog/`]: { body: { count: 0 } } });
    expect(await hasBlogPosts()).toBe(false);
    api({ [`${C}/blog/`]: DOWN });
    expect(await hasBlogPosts()).toBe(false);
    const fetch = api({ [`${C}/blog/my-post_1/`]: { body: { id: 5 } } });
    expect(await findBlogPost('my-post_1')).toEqual({ id: 5 });
    fetch.mockClear();
    for (const slug of ['../users', 'a/b', 'a b', '', 'пост?x=1']) expect(await findBlogPost(slug)).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });

  it('real ads of the home page are told from the demo ones', async () => {
    const { getHomeListings } = await import('./home-listings');
    const ad = (id: number, description: string) => ({ id, description });
    api({ '/api/v1/local/listings/': { body: { count: 40, results: [ad(1, 'BMW'), ad(2, '[DEMO] Audi'), ad(3, 'про [DEMO]')] } } });
    expect(await getHomeListings()).toEqual({ items: [ad(1, 'BMW'), ad(3, 'про [DEMO]')], count: 39, exact: false });
    api({ '/api/v1/local/listings/': { body: { count: 1, results: [ad(1, 'BMW')] } } });
    expect(await getHomeListings()).toEqual({ items: [ad(1, 'BMW')], count: 1, exact: true });
    api({ '/api/v1/local/listings/': DOWN });
    expect(await getHomeListings()).toBeNull();
  });
});

describe('sections of the menu', () => {
  const PATHS = {
    landings: ['/api/v1/landings/', { results: [{ slug: 'a' }] }], howItWorks: ['/api/v1/content/how-it-works/', { published: true }],
    about: ['/api/v1/site-settings/', { about_text: 'Про нас' }], customs: ['/api/v1/content/articles/customs/', { title: 'x' }],
    prices: ['/api/v1/content/prices/', { results: [1] }], cases: ['/api/v1/content/cases/', { results: [1] }], blog: ['/api/v1/content/blog/', { count: 2 }],
  } as const;
  it.each(Object.entries(PATHS))('%s is shown by its own content only', async (name, [path, body]) => {
    const { getSiteSections } = await import('./sections.server');
    api({ [path]: { body } });
    const { content } = await getSiteSections();
    expect(Object.entries(content).filter(([, shown]) => shown).map(([key]) => key)).toEqual([name]);
  });
  it('flags come from the settings and stay in the menu while the API restarts', async () => {
    const { getSiteSections } = await import('./sections.server');
    api(settings({ lots_enabled: true }));
    expect((await getSiteSections()).flags).toMatchObject({ lots: true, b2b: false });
    mockFetch(() => DOWN);
    const { flags, content } = await getSiteSections();
    expect(flags).toMatchObject({ lots: true, b2b: false });
    expect(Object.values(content).some(Boolean)).toBe(false);
  });
  it('with no answer ever received everything is closed', async () => {
    const { getSiteSections } = await import('./sections.server');
    mockFetch(() => DOWN);
    const { flags, content } = await getSiteSections();
    expect([...Object.values(flags), ...Object.values(content)].some(Boolean)).toBe(false);
  });
});

describe('pages of models', () => {
  const L = '/api/v1/landings';
  it('the time a page is kept', async () => {
    const { landingRevalidate } = await import('./landings');
    for (const [value, seconds] of [['300', 300], ['0', 0], ['-1', 60], ['1.5', 60], ['abc', 60]] as const) {
      vi.stubEnv('LANDING_REVALIDATE_SECONDS', value);
      expect(landingRevalidate(), value).toBe(seconds);
    }
    vi.stubEnv('LANDING_REVALIDATE_SECONDS', undefined);
    expect(landingRevalidate()).toBe(60);
  });

  it.each([['getLanding', `${L}/a%2Fb/`], ['getAdLanding', `${L}/ad/a%2Fb/`], ['getSelection', `${L}/selections/a%2Fb/`]] as const)(
    '%s tells «there is none» from «the API is down»', async (name, path) => {
      const get = (await import('./landings'))[name];
      vi.stubEnv('LANDING_REVALIDATE_SECONDS', '15');
      const fetch = api({ [path]: { body: { slug: 'a' } } });
      expect(await get('a/b')).toEqual({ status: 'ok', data: { slug: 'a' } });
      expect(fetch.mock.calls[0][1]).toMatchObject({ headers: {}, next: { revalidate: 15 } });
      api({});
      expect(await get('a/b')).toEqual({ status: 'notfound' });
      api({ [path]: { status: 500, body: {} } });
      expect(await get('a/b')).toEqual({ status: 'error' });
      api({ [path]: DOWN });
      expect(await get('a/b')).toEqual({ status: 'error' });
    });

  it('lists: what is published, and nothing during an outage', async () => {
    const l = await import('./landings');
    const fetch = api({ [`${L}/`]: { body: { intro: 'i', results: [{ slug: 'a' }, { slug: 'b' }] } }, [`${L}/selections/`]: { body: { results: [{ slug: 's' }] } } });
    expect(await l.getLandingHub(7)).toEqual({ intro: 'i', results: [{ slug: 'a' }, { slug: 'b' }] });
    expect(fetch.mock.calls[0][1]).toMatchObject({ next: { revalidate: 7 }, headers: {} });
    expect(await l.getSelections(8)).toEqual([{ slug: 's' }]);
    expect(fetch.mock.calls.at(-1)![1]).toMatchObject({ next: { revalidate: 8 }, headers: {} });
    expect(await l.hasLandings()).toBe(true);
    api({ [`${L}/`]: { body: { intro: '', results: [] } } });
    expect(await l.hasLandings()).toBe(false);
    for (const reply of [DOWN, { status: 500, body: { results: [1] } }]) {
      api({ [`${L}/`]: reply, [`${L}/selections/`]: reply });
      expect([await l.getLandingHub(), await l.getLandingList(), await l.getSelections(), await l.hasLandings()])
        .toEqual([null, null, [], false]);
    }
  });

  it('the example of the home page: the chosen one, else the first', async () => {
    const { getHomeExample } = await import('./landings');
    api({ [`${L}/a/`]: { body: { slug: 'a' } }, [`${L}/b/`]: { body: { slug: 'b' } } });
    const list = [{ slug: 'a' }, { slug: 'b', is_home_example: true }] as LandingListItem[];
    expect(await getHomeExample(list)).toEqual({ slug: 'b' });
    expect(await getHomeExample([list[0]])).toEqual({ slug: 'a' });
    expect(await getHomeExample([{ slug: 'gone' } as LandingListItem])).toBeNull();
    expect([await getHomeExample([]), await getHomeExample(null)]).toEqual([null, null]);
  });

  it('the calculator opens with the numbers of the page', async () => {
    const { calculatorHref } = await import('./landings');
    const href = (inputs: object) => calculatorHref(inputs as Parameters<typeof calculatorHref>[0]);
    expect(href({
      auction_price_usd: '8000.00', engine_cc: 2000, fuel_type: 'petrol', vehicle_year: 2020, auction: 'copart', us_port: 'nj',
      auction_location: 'east', eu_port: 'klaipeda', battery_capacity_kwh: '75.5', hybrid_engine: 'diesel', secret: 'x',
    })).toBe('/calculator?auction_price_usd=8000&engine_cc=2000&fuel_type=petrol&year=2020&auction=copart&us_port=nj'
      + '&auction_location=east&eu_port=klaipeda&battery_capacity_kwh=75.5&hybrid_engine=diesel');
    for (const price of ['0', '-1', 'abc', undefined]) expect(href({ auction_price_usd: price })).toBe('/calculator');
  });

  it('similar models: the same make first, never the page itself', async () => {
    const { similarLandings } = await import('./landings');
    const list = [['a', 'Audi'], ['b', 'BMW'], ['c', ' bmw '], ['d', 'BMW'], ['e', 'Kia']].map(([slug, make]) => ({ slug, make })) as LandingListItem[];
    const slugs = (...rest: [string, string, number?]) => similarLandings(list, ...rest).map((l) => l.slug);
    expect(slugs('d', ' Bmw')).toEqual(['b', 'c', 'a', 'e']);
    expect(slugs('d', 'BMW', 2)).toEqual(['b', 'c']);
    expect(slugs('d', 'BMW', -1)).toEqual([]);
    expect(similarLandings(null, 'd', 'BMW')).toEqual([]);
    expect(similarLandings(Array.from({ length: 9 }, (_, i) => ({ ...list[0], slug: `${i}` })), 'x', 'Audi')).toHaveLength(6);
  });
});
