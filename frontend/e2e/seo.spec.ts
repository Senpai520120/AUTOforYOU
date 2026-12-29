/**
 * E2E: SEO (task 6.3a): sitemap, robots, canonical, noindex, title of legal pages, lot redirect.
 * Block «OG» (task 6.3b): preview tags, opengraph-image pictures, closed objects.
 * The mode of the stack (C2C, LOTS) is read from /api/v1/site-settings/; blocks of foreign modes are skipped
 * with a reason.
 */
import type { APIRequestContext } from '@playwright/test';
import { test, expect } from './fixtures';

const GUEST = { cookies: [], origins: [] };
const LEGAL = ['/privacy', '/terms', '/rules', '/refund', '/cookies'] as const;

type Item = { id: number; status?: string; vehicle_detail?: { make: string; model: string; year: number } };
let c2c = false;
let lots = false;
let localIds: number[] = [];
let lotSlugs: { id: number; slug: string }[] = [];

async function allPages(ctx: APIRequestContext, path: string): Promise<Item[]> {
  const out: Item[] = [];
  for (let page = 1; page < 500; page++) {
    const res = await ctx.get(`${path}${path.includes('?') ? '&' : '?'}page=${page}`);
    expect(res.status()).toBe(200);
    const body = await res.json();
    out.push(...body.results);
    if (!body.next) break;
  }
  return out;
}

const sitemapPaths = (xml: string) =>
  [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => new URL(m[1]).pathname);
// Format as in lib/utils.ts::listingSlug.
const slugOf = (l: Item) => {
  const v = l.vehicle_detail!;
  return `${l.id}-${`${v.make}-${v.model}-${v.year}`.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')}`;
};
const canonicalPath = async (page: import('@playwright/test').Page) =>
  new URL((await page.locator('link[rel="canonical"]').getAttribute('href'))!).pathname;

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const s = await (await ctx.get('/api/v1/site-settings/')).json();
  c2c = s.c2c_enabled === true;
  lots = s.lots_enabled === true;
  if (c2c) localIds = (await allPages(ctx, '/api/v1/local/listings/')).map((l) => l.id);
  if (lots) {
    const items = [
      ...(await allPages(ctx, '/api/v1/listings/?status=in_stock')),
      ...(await allPages(ctx, '/api/v1/listings/?status=in_transit')),
    ];
    lotSlugs = items.map((l) => ({ id: l.id, slug: slugOf(l) }));
  }
  await ctx.dispose();
});

test.describe('SEO: page metadata', () => {
  test.use({ storageState: GUEST });

  for (const path of ['/', ...LEGAL]) {
    test(`${path}: title з AUTOforYOU рівно один раз, description, canonical, lang=uk @smoke`, async ({ page }) => {
      const resp = await page.goto(path);
      expect(resp?.status()).toBe(200);
      const title = await page.title();
      expect(title.split('AUTOforYOU').length - 1, title).toBe(1);
      await expect(page.locator('html')).toHaveAttribute('lang', 'uk');
      const desc = await page.locator('meta[name="description"]').getAttribute('content');
      expect((desc ?? '').length).toBeGreaterThan(20);
      expect((desc ?? '').length).toBeLessThanOrEqual(160);
      expect(await canonicalPath(page)).toBe(path);
      expect(await page.locator('link[rel="canonical"]').getAttribute('href')).not.toContain('?');
    });
  }

  test('home: title, h1 and description contain «пригон» (10.9) @smoke', async ({ page }) => {
    await page.goto('/');
    expect((await page.title()).toLowerCase()).toContain('пригон');
    expect(((await page.locator('h1').first().textContent()) ?? '').toLowerCase()).toContain('пригон');
    const desc = (await page.locator('meta[name="description"]').getAttribute('content')) ?? '';
    expect(desc.toLowerCase()).toContain('пригон');
    expect(desc.length).toBeLessThanOrEqual(160);
  });

  test('/ua: canonical without query; with page - indexed, with a filter - noindex', async ({ page }) => {
    test.skip(!c2c, 'C2C вимкнено: /ua віддає «Скоро»');
    await page.goto('/ua?page=2');
    expect(await canonicalPath(page)).toBe('/ua');
    expect(await page.locator('meta[name="robots"]').getAttribute('content')).not.toContain('noindex');

    await page.goto('/ua?fuel_type=diesel');
    expect(await canonicalPath(page)).toBe('/ua');
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', /noindex/);
  });

  test('local listing card: canonical /local/<id>, title without a double suffix', async ({ page }) => {
    test.skip(!c2c || localIds.length === 0, 'C2C вимкнено або немає активних оголошень (e2e_seed)');
    const id = localIds[0];
    const resp = await page.goto(`/local/${id}`);
    expect(resp?.status()).toBe(200);
    expect(await canonicalPath(page)).toBe(`/local/${id}`);
    const title = await page.title();
    expect(title.split('AUTOforYOU').length - 1, title).toBe(1);
    const desc = await page.locator('meta[name="description"]').getAttribute('content');
    expect((desc ?? '').length).toBeLessThanOrEqual(160);
  });

  test('listing card of a lot: canonical = slug URL', async ({ page }) => {
    test.skip(!lots || lotSlugs.length === 0, 'LOTS_ENABLED=false (ВОЛНА-1) або лотів немає');
    const { slug } = lotSlugs[0];
    await page.goto(`/listings/${slug}`);
    expect(await canonicalPath(page)).toBe(`/listings/${slug}`);
  });
});

test.describe('SEO: noindex on closed and private pages', () => {
  test.use({ storageState: GUEST });

  // /me and /local/new of a guest are redirected by proxy.ts to /login (also noindex) - we check the final
  // page.
  // /b2b and /dealers/apply on WAVE-1 - 404, and Next adds noindex to 404 as well.
  for (const path of ['/me', '/login', '/register', '/b2b', '/local/new', '/dealers/apply', '/calculator']) {
    test(`${path}: meta robots містить noindex`, async ({ page }) => {
      await page.goto(path);
      await expect(page.locator('meta[name="robots"]').first()).toHaveAttribute('content', /noindex/);
    });
  }

  test('/calculator: noindex, but OG tags are kept', async ({ page }) => {
    await page.goto('/calculator');
    await expect(page.locator('meta[property="og:title"]')).toHaveCount(1);
    await expect(page.locator('meta[property="og:site_name"]')).toHaveAttribute('content', 'AUTOforYOU');
    await expect(page.locator('meta[property="og:locale"]')).toHaveAttribute('content', 'uk_UA');
  });

  test('pending listing: 404 for a guest', async ({ api, page }) => {
    test.skip(!c2c, 'C2C вимкнено');
    const seller = await api('seller');
    const mine = await (await seller.get('/api/v1/local/my-listings/')).json();
    const pending = (mine.results ?? mine).find((l: { status: string }) => l.status === 'pending');
    test.skip(!pending, 'у фікстурі немає pending-оголошення продавця');
    const resp = await page.goto(`/local/${pending.id}`);
    expect(resp?.status()).toBe(404);
  });
});

test.describe('SEO: sitemap.xml', () => {
  test('static pages are present, private ones and /calculator are absent, comparison by exact path', async ({ request }) => {
    const res = await request.get('/sitemap.xml');
    expect(res.status()).toBe(200);
    const paths = sitemapPaths(await res.text());
    for (const p of ['/', ...LEGAL]) expect(paths, p).toContain(p);
    for (const p of ['/me', '/b2b', '/local/new', '/calculator', '/login', '/register', '/dealers/apply']) {
      expect(paths, p).not.toContain(p);
    }
  });

  test('/ua is an exact <loc> element when C2C is on', async ({ request }) => {
    test.skip(!c2c, 'C2C вимкнено: /ua у sitemap не включається');
    expect(sitemapPaths(await (await request.get('/sitemap.xml')).text())).toContain('/ua');
  });

  test('all active local listings (all API pages) are in the sitemap, pending - not', async ({ request, api }) => {
    test.skip(!c2c, 'C2C вимкнено: оголошень у sitemap немає');
    // The sitemap caches the catalog for 600 s (app/sitemap.ts), and c2c-lifecycle.spec flips the
    // statuses of the `lifecycle` user's listings on purpose, so those are left out of the comparison.
    // The rest is read right before and right after the sitemap: everything active at both moments
    // must be in the map, and nothing that was active at neither moment may appear.
    const lifecycle = await api('lifecycle');
    const lcIds = ((await (await lifecycle.get('/api/v1/local/my-listings/')).json()).results as { id: number }[])
      .map((l) => l.id);
    expect(lcIds.length).toBeGreaterThan(0);
    // my-listings hides soft-deleted rows, so LcDelete vanishes from it once c2c-lifecycle deletes it,
    // while the cached sitemap may still list it. e2e_seed creates the lifecycle listings in one loop,
    // so their ids are contiguous: exclude the whole range.
    const mutated = new Set<string>();
    for (let id = Math.min(...lcIds); id <= Math.max(...lcIds); id++) mutated.add(`/local/${id}`);
    const ids = async () => new Set(
      (await allPages(request, '/api/v1/local/listings/')).map((l) => `/local/${l.id}`).filter((p) => !mutated.has(p)),
    );
    const before = await ids();
    const paths = sitemapPaths(await (await request.get('/sitemap.xml')).text());
    const after = await ids();
    const inMap = new Set(paths.filter((u) => /^\/local\/\d+$/.test(u) && !mutated.has(u)));
    const stable = [...before].filter((p) => after.has(p));
    expect(stable.length).toBeGreaterThan(0);
    expect(stable.filter((p) => !inMap.has(p))).toEqual([]);
    expect([...inMap].filter((p) => !before.has(p) && !after.has(p))).toEqual([]);

    const seller = await api('seller');
    const mine = await (await seller.get('/api/v1/local/my-listings/')).json();
    for (const l of (mine.results ?? mine).filter((x: { status: string }) => x.status === 'pending')) {
      expect(paths).not.toContain(`/local/${l.id}`);
    }
  });

  test('lots in the sitemap have slug URLs; with LOTS_ENABLED=false there is no /listings', async ({ request }) => {
    const paths = sitemapPaths(await (await request.get('/sitemap.xml')).text());
    if (!lots) {
      expect(paths.filter((u) => u.startsWith('/listings'))).toEqual([]);
      return;
    }
    expect(paths.filter((u) => /^\/listings\/.+/.test(u)).sort()).toEqual(
      lotSlugs.map((l) => `/listings/${l.slug}`).sort(),
    );
  });
});

test.describe('SEO: robots.txt', () => {
  test('closes private sections, but not /media/', async ({ request }) => {
    const res = await request.get('/robots.txt');
    expect(res.status()).toBe(200);
    const lines = (await res.text()).split(/\r?\n/);
    for (const rule of ['/me$', '/me/', '/b2b$', '/b2b/', '/dealers/apply', '/local/new', '/local/*/edit', '/login', '/register', '/admin/', '/api/']) {
      expect(lines, rule).toContain(`Disallow: ${rule}`);
    }
    // A bare `/me` would block /media/ (listing photos) by prefix.
    expect(lines).not.toContain('Disallow: /me');
    expect(lines.filter((l) => l.startsWith('Disallow: /media'))).toEqual([]);
    expect(lines).not.toContain('Disallow: /calculator');
    expect(lines.some((l) => l.startsWith('Sitemap: ') && l.endsWith('/sitemap.xml'))).toBe(true);
  });
});

test.describe('SEO: canonical address of a lot (308)', () => {
  test('/listings/<id> and /listings/<id>-garbage → 308 to the slug URL', async ({ request }) => {
    test.skip(!lots || lotSlugs.length === 0, 'LOTS_ENABLED=false (ВОЛНА-1) або лотів немає');
    const { id, slug } = lotSlugs[0];
    for (const raw of [`${id}`, `${id}-wrong-tail`]) {
      const res = await request.get(`/listings/${raw}`, { maxRedirects: 0 });
      expect(res.status(), raw).toBe(308);
      expect(new URL(res.headers()['location'], 'http://x').pathname).toBe(`/listings/${slug}`);
    }
    expect((await request.get(`/listings/${slug}`, { maxRedirects: 0 })).status()).toBe(200);
  });

  test('with LOTS_ENABLED=false /listings/<id> → 404, not a redirect', async ({ request }) => {
    test.skip(lots, 'LOTS_ENABLED=true');
    const res = await request.get('/listings/1-toyota-camry-2020', { maxRedirects: 0 });
    expect(res.status()).toBe(404);
  });
});

// ---------------------------------------------------------------------------------------------
// OG (task 6.3b): preview tags and pictures. The picture is fetched by path from og:image at the stand's
// baseURL:
// SITE_URL in the build may be the production domain, which is not visible from the test environment.
// ---------------------------------------------------------------------------------------------
test.describe('OG: preview tags and pictures', () => {
  test.use({ storageState: GUEST });

  type Pg = import('@playwright/test').Page;
  const meta = (page: Pg, sel: string) => page.locator(`meta[${sel}]`).first().getAttribute('content');

  async function expectFullPreview(page: Pg, request: APIRequestContext, path: string) {
    const resp = await page.goto(path);
    expect(resp?.status(), path).toBe(200);
    const canonical = (await page.locator('link[rel="canonical"]').getAttribute('href'))!;
    expect(await meta(page, 'property="og:title"'), path).toBeTruthy();
    const desc = await meta(page, 'property="og:description"');
    expect((desc ?? '').length).toBeGreaterThan(0);
    expect((desc ?? '').length).toBeLessThanOrEqual(160);
    expect(await meta(page, 'property="og:url"')).toBe(canonical);
    expect(canonical).not.toContain('?');
    // Not lost when openGraph is overridden by the page (a merge trap with the layout).
    expect(await meta(page, 'property="og:site_name"')).toBe('AUTOforYOU');
    expect(await meta(page, 'property="og:locale"')).toBe('uk_UA');
    expect(await meta(page, 'property="og:image:alt"')).toBeTruthy();
    expect(await meta(page, 'name="twitter:card"')).toBe('summary_large_image');
    const image = (await meta(page, 'property="og:image"'))!;
    expect(image, path).toMatch(/^https?:\/\//);
    expect(new URL(image).protocol).toBe(new URL(canonical).protocol);
    expect(await meta(page, 'name="twitter:image"')).toBe(image);
    const url = new URL(image);
    const img = await request.get(url.pathname + url.search);
    expect(img.status(), image).toBe(200);
    expect(img.headers()['content-type']).toBe('image/png');
    expect((await img.body()).length).toBeGreaterThan(1000);
    // The brand picture (/, /calculator, legal pages) is told apart from the card with data by the service
    // header.
    const expectedVariant = /^\/(local|listings)\/[^/]+/.test(path) ? undefined : 'brand';
    if (expectedVariant) expect(img.headers()['x-og-variant'], path).toBe(expectedVariant);
    else expect(['item', 'photo'], path).toContain(img.headers()['x-og-variant']);
    return image;
  }

  for (const path of ['/', '/calculator', '/privacy']) {
    test(`${path}: повний набір OG/Twitter, картинка 200 image/png @smoke`, async ({ page, request }) => {
      await expectFullPreview(page, request, path);
    });
  }

  test('/ua: OG set; with a filter og:url stays /ua', async ({ page, request }) => {
    test.skip(!c2c, 'C2C вимкнено: /ua віддає «Скоро»');
    await expectFullPreview(page, request, '/ua');
    await page.goto('/ua?fuel_type=diesel');
    expect(new URL((await meta(page, 'property="og:url"'))!).pathname).toBe('/ua');
  });

  test('/listings: OG set; with a filter og:url = /listings', async ({ page, request }) => {
    test.skip(!lots, 'LOTS_ENABLED=false (ВОЛНА-1): /listings віддає 404');
    await expectFullPreview(page, request, '/listings');
    await page.goto('/listings?make=bmw');
    expect(new URL((await meta(page, 'property="og:url"'))!).pathname).toBe('/listings');
  });

  test('/calculator: both noindex and an OG picture', async ({ page }) => {
    await page.goto('/calculator');
    await expect(page.locator('meta[name="robots"]').first()).toHaveAttribute('content', /noindex/);
    await expect(page.locator('meta[property="og:image"]')).toHaveCount(1);
  });

  test('local listing: full OG set, card 200 image/png', async ({ page, request }) => {
    test.skip(!c2c || localIds.length === 0, 'C2C вимкнено або немає активних оголошень (e2e_seed)');
    await expectFullPreview(page, request, `/local/${localIds[0]}`);
  });

  test('lot: full OG set; photos mode off - there are no Copart/IAAI photos and external hosts in og:image', async ({ page, request }) => {
    test.skip(!lots || lotSlugs.length === 0, 'LOTS_ENABLED=false (ВОЛНА-1) або лотів немає');
    const image = await expectFullPreview(page, request, `/listings/${lotSlugs[0].slug}`);
    // og:image is a generated card of this same site, not an auction photo.
    expect(new URL(image).pathname).toMatch(/^\/listings\/[^/]+\/opengraph-image/);
    for (const host of ['copart', 'iaai']) expect(image.toLowerCase()).not.toContain(host);
    expect(await page.content()).not.toMatch(/<meta[^>]+(og:image|twitter:image)[^>]+(copart|iaai)/i);
  });

  test('non-existent or invalid listing: picture 404', async ({ request }) => {
    test.skip(!c2c, 'C2C вимкнено: покриває тест нижче');
    expect((await request.get('/local/99999999/opengraph-image')).status()).toBe(404);
    expect((await request.get('/local/abc/opengraph-image')).status()).toBe(404);
  });

  test('/local: picture of an existing active listing - 200 with C2C, 404 when the section is off', async ({ api, request }) => {
    // The existing id is taken from the API (or from the seller's account, if the section is closed), so that a
    // 404 cannot be just "no record".
    let id = localIds[0];
    if (!c2c) {
      const mine = await (await (await api('seller')).get('/api/v1/local/my-listings/')).json();
      id = (mine.results ?? mine).find((l: { status: string }) => l.status === 'active')?.id;
    }
    test.skip(!id, 'у фікстурі немає активного оголошення (e2e_seed)');
    const res = await request.get(`/local/${id}/opengraph-image`);
    expect(res.status()).toBe(c2c ? 200 : 404);
  });

  test('/listings: picture of an existing lot - 200 with LOTS_ENABLED, 404 when the module is off', async ({ api, request }) => {
    let slug: string | undefined = lotSlugs[0]?.slug;
    if (!lots) {
      // There are no lots in the public API when the module is off: we take the id directly from the staff account.
      const res = await (await api('staff')).get('/api/v1/listings/?page=1');
      const first = res.status() === 200 ? ((await res.json()).results ?? [])[0] : undefined;
      slug = first ? slugOf(first) : undefined;
    }
    test.skip(!slug, 'у фікстурі немає лота (e2e_seed)');
    const res = await request.get(`/listings/${slug}/opengraph-image`);
    expect(res.status()).toBe(lots ? 200 : 404);
    if (lots) expect(res.headers()['x-og-variant']).toBe('item');
  });

  test('pending/hidden listing: 404 for the page and the picture, no og with data in the HTML', async ({ api, request }) => {
    test.skip(!c2c, 'C2C вимкнено');
    const seller = await api('seller');
    const mine = await (await seller.get('/api/v1/local/my-listings/')).json();
    const closed = (mine.results ?? mine).filter((l: { status: string }) => ['pending', 'hidden', 'rejected'].includes(l.status));
    test.skip(closed.length === 0, 'у фікстурі немає pending/hidden-оголошень продавця');
    for (const l of closed) {
      const page = await request.get(`/local/${l.id}`);
      expect(page.status(), `page ${l.id}`).toBe(404);
      expect(await page.text()).not.toMatch(/property="og:title" content="[^"]*(Toyota|Camry)/);
      expect((await request.get(`/local/${l.id}/opengraph-image`)).status(), `image ${l.id}`).toBe(404);
    }
  });

  test('card of an active listing is served as image/png (Cyrillic - pixels checked manually)', async ({ api, request }) => {
    test.skip(!c2c || localIds.length === 0, 'C2C вимкнено або немає активних оголошень');
    const seller = await api('seller');
    const mine = await (await seller.get('/api/v1/local/my-listings/')).json();
    const active = (mine.results ?? mine).find((l: { status: string }) => l.status === 'active');
    test.skip(!active, 'немає активного оголошення продавця');
    // There is no fixture with «ЇЄІҐ» in e2e_seed yet: we check the code and type, the look of the letters -
    // manually (LAUNCH_CHECKLIST).
    const res = await request.get(`/local/${active.id}/opengraph-image`);
    expect(res.status()).toBe(200);
    expect(res.headers()['content-type']).toBe('image/png');
    // The seed has a photo for the active listing (e2e_seed puts FIXTURE_PHOTOS); if the file is not found, the
    // seed creates it without a photo.
    expect(['photo', 'item']).toContain(res.headers()['x-og-variant']);
  });
});

// ─── JSON-LD and the text of /calculator (task 9.54) ───────────────────────────────

type Ld = Record<string, unknown>;
const ldBlocks = async (page: import('@playwright/test').Page): Promise<Ld[]> =>
  (await page.locator('script[type="application/ld+json"]').allTextContents()).map((t) => JSON.parse(t) as Ld);
/** Not a single empty value (string, null, empty object) in the markup. */
const noEmpty = (v: unknown): boolean => {
  if (v === null || v === undefined || v === '') return false;
  if (Array.isArray(v)) return v.every(noEmpty);
  if (typeof v === 'object') return Object.values(v as object).every(noEmpty);
  return true;
};
const crumbs = (b: Ld) => (b.itemListElement as { position: number; name: string; item: string }[]);

test.describe('SEO: JSON-LD (9.54)', () => {
  test.use({ storageState: GUEST });

  test('home: Organization, WebSite and FAQ, contacts match the site settings, no empty values', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    await page.goto('/');
    const blocks = await ldBlocks(page);
    const { faq } = await (await request.get('/api/v1/content/how-it-works/')).json();
    expect(blocks.map((b) => b['@type']).sort()).toEqual(
      faq.length ? ['FAQPage', 'Organization', 'WebSite'] : ['Organization', 'WebSite'],
    );
    for (const b of blocks) {
      expect(b['@context']).toBe('https://schema.org');
      expect(noEmpty(b)).toBe(true);
    }
    const org = blocks.find((b) => b['@type'] === 'Organization')!;
    const site = blocks.find((b) => b['@type'] === 'WebSite')!;
    expect(org.name).toBe('AUTOforYOU');
    expect(site.name).toBe('AUTOforYOU');
    expect(new URL(org.url as string).pathname).toBe('/');
    // Contacts - only from the settings: present in the API - present in the markup, absent - the key is absent
    // too.
    const email = s.support_email || s.privacy_email;
    if (s.phone) expect(org.telephone).toBe(s.phone); else expect(org).not.toHaveProperty('telephone');
    if (email) expect(org.email).toBe(email); else expect(org).not.toHaveProperty('email');
    if (s.owner_legal_name) expect(String(org.legalName)).toContain(s.owner_legal_name);
    else expect(org).not.toHaveProperty('legalName');
    if (s.owner_code) expect(JSON.stringify(blocks)).not.toContain(s.owner_code);
  });

  test('home without breadcrumbs, internal pages without Organization', async ({ page }) => {
    await page.goto('/');
    expect((await ldBlocks(page)).some((b) => b['@type'] === 'BreadcrumbList')).toBe(false);
    await page.goto('/prigon');
    expect((await ldBlocks(page)).some((b) => b['@type'] === 'Organization')).toBe(false);
  });

  const PAGES = [
    { path: '/prigon', names: ['Головна', 'Пригон авто з США'], urls: ['/', '/prigon'] },
    { path: '/calculator', names: ['Головна', 'Калькулятор вартості'], urls: ['/', '/calculator'] },
    { path: '/how-it-works', names: ['Головна', 'Як працює пригон'], urls: ['/', '/how-it-works'] },
  ];
  for (const p of PAGES) {
    test(`${p.path}: BreadcrumbList з позиціями, назвами й абсолютними адресами @smoke`, async ({ page }) => {
      await page.goto(p.path);
      if (p.path === '/how-it-works' && (await page.getByTestId('how-it-works-empty').count())) {
        test.skip(true, 'сторінка не опублікована: розмітки немає, сторінка noindex');
      }
      const lists = (await ldBlocks(page)).filter((b) => b['@type'] === 'BreadcrumbList');
      expect(lists).toHaveLength(1);
      expect(noEmpty(lists[0])).toBe(true);
      expect(crumbs(lists[0]).map((c) => c.position)).toEqual(p.names.map((_, i) => i + 1));
      expect(crumbs(lists[0]).map((c) => c.name)).toEqual(p.names);
      expect(crumbs(lists[0]).map((c) => new URL(c.item).pathname)).toEqual(p.urls);
    });
  }

  test('model page: breadcrumbs Home → Prigon → model', async ({ page, request }) => {
    const list = await (await request.get('/api/v1/landings/')).json();
    const slug = (list.results ?? list)[0]?.slug as string | undefined;
    test.skip(!slug, 'у стеку немає опублікованих сторінок моделей');
    await page.goto(`/prigon/${slug}`);
    const [b] = (await ldBlocks(page)).filter((x) => x['@type'] === 'BreadcrumbList');
    expect(crumbs(b).map((c) => c.position)).toEqual([1, 2, 3]);
    expect(crumbs(b).map((c) => new URL(c.item).pathname)).toEqual(['/', '/prigon', `/prigon/${slug}`]);
    expect(crumbs(b)[2].name.length).toBeGreaterThan(0);
  });

  test('CSP does not block the pages with markup: no script-src violations, markup is readable', async ({ page }) => {
    await page.addInitScript(() => {
      (window as unknown as { __csp: string[] }).__csp = [];
      document.addEventListener('securitypolicyviolation', (e) =>
        (window as unknown as { __csp: string[] }).__csp.push(e.violatedDirective));
    });
    for (const path of ['/', '/prigon', '/calculator']) {
      await page.goto(path);
      expect((await ldBlocks(page)).length).toBeGreaterThan(0);
      const violations = await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp);
      expect(violations.filter((v) => v.startsWith('script-src'))).toEqual([]);
    }
  });
});

test.describe('JSON-LD: building the markup without a browser (9.54)', () => {
  const SITE = { name: 'AUTOforYOU', url: 'https://example.test' };
  const KEYS = ['@context', '@type', 'name', 'url'];

  test('empty and whitespace details are not output', async () => {
    const { buildOrganizationLd } = await import('../lib/jsonld-core');
    expect(Object.keys(buildOrganizationLd(SITE)).sort()).toEqual(KEYS);
    expect(Object.keys(buildOrganizationLd(SITE, { telephone: '   ', address: '\n', email: '', legalName: ' ' })).sort())
      .toEqual(KEYS);
    const full = buildOrganizationLd(SITE, { legalName: 'ФОП Іваненко І. І.', telephone: '+380501112233',
      email: 'help@example.test', address: 'м. Київ, вул. Тестова, 1' });
    expect(full).toMatchObject({ legalName: 'ФОП Іваненко І. І.', telephone: '+380501112233', email: 'help@example.test',
      address: { '@type': 'PostalAddress', streetAddress: 'м. Київ, вул. Тестова, 1' } });
  });

  test('sameAs only from an http(s) address', async () => {
    const { buildOrganizationLd } = await import('../lib/jsonld-core');
    expect(buildOrganizationLd(SITE, { sameAs: 'javascript:alert(1)' })).not.toHaveProperty('sameAs');
    expect(buildOrganizationLd(SITE, { sameAs: 'https://t.me/afy' })).toHaveProperty('sameAs', ['https://t.me/afy']);
  });

  test('text from the admin does not close <script>: <, >, & and U+2028 are escaped, JSON is returned unchanged', async () => {
    const { buildOrganizationLd, jsonLdString } = await import('../lib/jsonld-core');
    const evil = '</script><script>alert(1)</script> & x\u2028y\u2029z';
    const text = jsonLdString(buildOrganizationLd(SITE, { legalName: evil, address: evil }));
    for (const ch of ['<', '>', '&', '\u2028', '\u2029']) expect(text).not.toContain(ch);
    expect(JSON.parse(text).legalName).toBe(evil);
    expect(JSON.parse(text).address.streetAddress).toBe(evil);
  });

  test('breadcrumbs: an empty name is dropped, positions without gaps, addresses are absolute', async () => {
    const { buildBreadcrumbLd } = await import('../lib/jsonld-core');
    const ld = buildBreadcrumbLd(SITE.url, [{ name: 'A', path: '/' }, { name: '  ', path: '/x' }, { name: 'B', path: '/b' }]);
    expect(ld.itemListElement).toEqual([
      { '@type': 'ListItem', position: 1, name: 'A', item: 'https://example.test/' },
      { '@type': 'ListItem', position: 2, name: 'B', item: 'https://example.test/b' },
    ]);
  });
});

test.describe('SEO: /calculator - text, canonical, noindex (9.54)', () => {
  test.use({ storageState: GUEST });

  test('H1, the block «Як рахуємо» without numbers, links to /prigon and /how-it-works', async ({ page }) => {
    await page.goto('/calculator');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Калькулятор вартості/);
    const block = page.getByTestId('calculator-how-we-count');
    await expect(block).toBeVisible();
    await expect(block.getByRole('heading', { name: 'Як рахуємо' })).toBeVisible();
    expect(await block.textContent()).not.toMatch(/\d/);
    await expect(block.getByRole('link', { name: 'Пригон за моделями' })).toHaveAttribute('href', '/prigon');
    await expect(block.getByRole('link', { name: 'Як працює пригон' })).toHaveAttribute('href', '/how-it-works');
  });

  test('address with a query: canonical to /calculator without query, noindex stays', async ({ page }) => {
    await page.goto('/calculator?auction_price_usd=5000&year=2019&utm_source=tg');
    const href = (await page.locator('link[rel="canonical"]').getAttribute('href'))!;
    expect(new URL(href).pathname + new URL(href).search).toBe('/calculator');
    await expect(page.locator('meta[name="robots"]').first()).toHaveAttribute('content', /noindex/);
  });

  test('/calculator is not in the sitemap (noindex is removed only after checking the rates)', async ({ request }) => {
    const xml = await (await request.get('/sitemap.xml')).text();
    expect(sitemapPaths(xml)).not.toContain('/calculator');
  });

  test('internal links: /prigon → calculator, /how-it-works → /prigon', async ({ page }) => {
    await page.goto('/prigon');
    await expect(page.getByTestId('prigon-link-calculator')).toHaveAttribute('href', '/calculator');
    await page.goto('/how-it-works');
    test.skip((await page.getByTestId('how-it-works-empty').count()) > 0, 'сторінка не опублікована');
    await expect(page.getByTestId('how-link-prigon')).toHaveAttribute('href', '/prigon');
  });
});

// ─── JSON-LD Car + Offer (task 12.1) ─────────────────────────────────────────

test.describe('JSON-LD Car/Offer: building without a browser (12.1)', () => {
  const base = { url: 'https://example.test/x', make: 'Toyota', model: 'Camry', year: 2018, price: '9000.00', currency: 'USD' };
  const VIN = '1HGCM82633A004352';

  test('Offer: price as a string without float, currency, availability for each status', async () => {
    const { buildVehicleOfferLd, availabilityForLot, availabilityForLocal } = await import('../lib/jsonld-core');
    const ld = buildVehicleOfferLd({ ...base, price: '12345.60', availability: 'InStock' })!;
    expect(ld['@type']).toBe('Car');
    expect(ld['@context']).toBe('https://schema.org');
    expect(ld.offers).toEqual({
      '@type': 'Offer', price: '12345.60', priceCurrency: 'USD',
      availability: 'https://schema.org/InStock', url: 'https://example.test/x',
    });
    expect(availabilityForLot('in_stock')).toBe('InStock');
    expect(availabilityForLot('in_transit')).toBe('PreOrder');
    expect(availabilityForLot('sold')).toBe('OutOfStock');
    expect(availabilityForLot('whatever')).toBeNull();
    expect(availabilityForLocal('active')).toBe('InStock');
    expect(availabilityForLocal('sold')).toBe('OutOfStock');
    for (const s of ['draft', 'pending', 'rejected', 'expired', 'hidden']) expect(availabilityForLocal(s)).toBeNull();
    const sold = buildVehicleOfferLd({ ...base, availability: availabilityForLocal('sold') })!;
    expect((sold.offers as { availability: string }).availability).toBe('https://schema.org/OutOfStock');
  });

  test('no markup: unknown status, non-numeric price, foreign currency', async () => {
    const { buildVehicleOfferLd } = await import('../lib/jsonld-core');
    expect(buildVehicleOfferLd({ ...base, availability: null })).toBeNull();
    expect(buildVehicleOfferLd({ ...base, price: '1e3', availability: 'InStock' })).toBeNull();
    expect(buildVehicleOfferLd({ ...base, price: '', availability: 'InStock' })).toBeNull();
    expect(buildVehicleOfferLd({ ...base, currency: 'XXX', availability: 'InStock' })).toBeNull();
  });

  test('mileage KMT, engine volume, empty values are absent', async () => {
    const { buildVehicleOfferLd } = await import('../lib/jsonld-core');
    const ld = buildVehicleOfferLd({ ...base, availability: 'InStock', mileageKm: 120000, engineCc: 1600,
      fuelType: ' ', images: ['', 'javascript:x', 'https://example.test/a.jpg'] })!;
    expect(ld.mileageFromOdometer).toEqual({ '@type': 'QuantitativeValue', value: 120000, unitCode: 'KMT' });
    expect(ld.vehicleModelDate).toBe('2018');
    expect(ld.image).toEqual(['https://example.test/a.jpg']);
    expect(ld).not.toHaveProperty('fuelType');
    const bare = buildVehicleOfferLd({ ...base, year: null, availability: 'InStock' })!;
    for (const k of ['mileageFromOdometer', 'vehicleEngine', 'image', 'vehicleModelDate', 'vehicleIdentificationNumber']) {
      expect(bare).not.toHaveProperty(k);
    }
  });

  test('VIN: only valid 17 characters (without I, O, Q), otherwise there is no key', async () => {
    const { buildVehicleOfferLd } = await import('../lib/jsonld-core');
    const make = (vin?: string | null) => buildVehicleOfferLd({ ...base, availability: 'InStock', vin })!;
    expect(make(VIN)).toHaveProperty('vehicleIdentificationNumber', VIN);
    for (const bad of ['E2ERETAIL0000001', '1HGCM82633A00435I', '1HGCM82633A0043520', '', null, undefined]) {
      expect(make(bad as string | null | undefined)).not.toHaveProperty('vehicleIdentificationNumber');
    }
  });

  test('landing: Offer with an approximate price only when it is passed, without availability', async () => {
    const { buildCarLd } = await import('../lib/jsonld-core');
    const car = buildCarLd({ url: 'https://example.test/p', make: 'A', model: 'B', estimateUsd: '12345.00' });
    expect(car.offers).toMatchObject({ '@type': 'Offer', price: '12345.00', priceCurrency: 'USD' });
    expect(car.offers).not.toHaveProperty('availability');
  });

  test('landing: Car without Offer and without price; year only when the range is one year', async () => {
    const { buildCarLd } = await import('../lib/jsonld-core');
    const range = buildCarLd({ url: 'https://example.test/p', make: 'Tesla', model: 'Model 3', year: 2018, yearTo: 2022 });
    expect(range['@type']).toBe('Car');
    expect(range).not.toHaveProperty('offers');
    expect(range).not.toHaveProperty('vehicleModelDate');
    expect(JSON.stringify(range)).not.toMatch(/price|Offer/i);
    expect(buildCarLd({ url: 'https://example.test/p', make: 'A', model: 'B', year: 2020, yearTo: 2020 }))
      .toHaveProperty('vehicleModelDate', '2020');
  });

  test('description with </script> is escaped', async () => {
    const { buildVehicleOfferLd, jsonLdString } = await import('../lib/jsonld-core');
    const ld = buildVehicleOfferLd({ ...base, model: '</script><b>&', availability: 'InStock' })!;
    const text = jsonLdString(ld);
    for (const ch of ['<', '>', '&']) expect(text).not.toContain(ch);
    expect(JSON.parse(text).model).toBe('</script><b>&');
  });
});

test.describe('SEO: JSON-LD Car/Offer on the pages (12.1)', () => {
  test.use({ storageState: GUEST });
  const cars = (b: Ld[]) => b.filter((x) => x['@type'] === 'Car');

  test('/local/<id> active: Car+Offer matches the API, InStock, without VIN and PII', async ({ page, request }) => {
    test.skip(!c2c || !localIds.length, 'C2C вимкнено або немає оголошень');
    const id = localIds[0];
    const api = await (await request.get(`/api/v1/local/listings/${id}/`)).json();
    await page.goto(`/local/${id}`);
    const blocks = await ldBlocks(page);
    const [car] = cars(blocks);
    expect(cars(blocks)).toHaveLength(1);
    expect(noEmpty(car)).toBe(true);
    const offer = car.offers as Record<string, unknown>;
    expect(offer.price).toBe(api.price);
    expect(offer.priceCurrency).toBe(api.currency);
    expect(offer.availability).toBe('https://schema.org/InStock');
    expect(car.vehicleModelDate).toBe(String(api.year));
    expect((car.mileageFromOdometer as { value: number }).value).toBe(api.mileage_km);
    expect(car).not.toHaveProperty('vehicleIdentificationNumber');
    const text = JSON.stringify(blocks);
    for (const secret of [api.owner_name, api.contact_phone, api.city_name, api.region_name, '+380671112233']) {
      if (secret) expect(text).not.toContain(secret);
    }
    expect(text).not.toMatch(/seller|telephone|owner/i);
  });

  test('/local/<id>: pending and non-existent id - 404 without Car/Offer', async ({ page, api }) => {
    test.skip(!c2c, 'C2C вимкнено');
    const seller = await api('seller');
    const body = await (await seller.get('/api/v1/local/my-listings/')).json();
    const items: { id: number; make: string; model: string; status: string }[] = Array.isArray(body) ? body : body.results;
    const pending = items.find((l) => l.status === 'pending');
    expect(pending, 'e2e_seed: немає pending-оголошення').toBeTruthy();
    for (const id of [pending!.id, 99999999]) {
      const resp = await page.goto(`/local/${id}`);
      expect(resp?.status()).toBe(404);
      expect(cars(await ldBlocks(page))).toHaveLength(0);
      expect(await page.locator('script[type="application/ld+json"]', { hasText: 'Offer' }).count()).toBe(0);
    }
  });

  test('/listings/<slug> retail: Car+Offer, VIN only valid and matching the API, no lot_number', async ({ page, request }) => {
    test.skip(!lots || !lotSlugs.length, 'модуль лотів вимкнено або немає лотів');
    const { id, slug } = lotSlugs[0];
    const api = await (await request.get(`/api/v1/listings/${id}/`)).json();
    await page.goto(`/listings/${slug}`);
    const blocks = await ldBlocks(page);
    const [car] = cars(blocks);
    expect(cars(blocks)).toHaveLength(1);
    expect(noEmpty(car)).toBe(true);
    const offer = car.offers as Record<string, unknown>;
    expect(offer.price).toBe(api.price);
    expect(offer.priceCurrency).toBe(api.currency);
    expect(offer.availability).toBe(api.status === 'in_transit' ? 'https://schema.org/PreOrder' : 'https://schema.org/InStock');
    const vin = api.vehicle_detail.vin as string;
    if (/^[A-HJ-NPR-Z0-9]{17}$/.test(vin)) expect(car.vehicleIdentificationNumber).toBe(vin);
    else expect(car).not.toHaveProperty('vehicleIdentificationNumber');
    const text = JSON.stringify(blocks);
    expect(text).not.toContain(api.vehicle_detail.lot_number);
    expect(text).not.toMatch(/lot_number|seller/i);
  });

  test('/listings/<id> wholesale lot for a guest - 404 without Car/Offer', async ({ page, api }) => {
    test.skip(!lots, 'модуль лотів вимкнено');
    const seller = await api('seller');
    const res = await seller.get('/api/v1/listings/?channel=wholesale');
    const body = await res.json();
    const items: { id: number; channel?: string }[] = Array.isArray(body) ? body : body.results ?? [];
    const wholesale = items.find((l) => l.channel === 'wholesale');
    test.skip(!wholesale, 'у стеку немає wholesale-лота, видимого продавцю');
    const resp = await page.goto(`/listings/${wholesale!.id}`);
    expect(resp?.status()).toBe(404);
    expect(cars(await ldBlocks(page))).toHaveLength(0);
  });

  test('/prigon/<slug>: Car without Offer and price, availability is not declared', async ({ page, request }) => {
    const list = await (await request.get('/api/v1/landings/')).json();
    const slug = (list.results ?? list)[0]?.slug as string | undefined;
    test.skip(!slug, 'у стеку немає опублікованих сторінок моделей');
    await page.goto(`/prigon/${slug}`);
    const blocks = await ldBlocks(page);
    expect(cars(blocks)).toHaveLength(1);
    expect(noEmpty(cars(blocks)[0])).toBe(true);
    const text = JSON.stringify(cars(blocks)[0]);
    expect(text).not.toMatch(/Offer|price|availability|vehicleIdentificationNumber/);
  });
});

test.describe('SEO: /customs (13.21)', () => {
  test('published page: without noindex, with a link to the calculator, is in the sitemap', async ({ page, request }) => {
    test.setTimeout(90_000);
    await expect(async () => {
      expect((await page.goto('/customs'))?.status()).toBe(200);
      expect(sitemapPaths(await (await request.get('/sitemap.xml')).text())).toContain('/customs');
    }).toPass({ timeout: 70_000, intervals: [5_000] });
    await expect(page.getByRole('heading', { level: 1 })).toContainText('[E2E] З чого складається сума');
    expect(await page.locator('meta[name="robots"]').getAttribute('content')).not.toContain('noindex');
    await expect(page.getByTestId('customs-link-calculator')).toHaveAttribute('href', '/calculator');
  });

  test('API returns only known published pages', async ({ request }) => {
    expect((await request.get('/api/v1/content/articles/no-such/')).status()).toBe(404);
  });
});

test.describe('Calculator by link (12.2)', () => {
  const query = 'auction_price_usd=5000&fuel_type=petrol&engine_cc=2000&vehicle_year=2019';

  test('GET returns the approximate calculation without saving and noindex', async ({ request }) => {
    const res = await request.get(`/api/v1/pricing/calculate/?${query}`);
    expect(res.status()).toBe(200);
    expect(res.headers()['x-robots-tag']).toContain('noindex');
    const body = await res.json();
    expect(body.is_estimate).toBe(true);
    expect(body).not.toHaveProperty('calculation_id');
    expect((await (await request.get('/robots.txt')).text())).toContain('Allow: /api/v1/pricing/calculate/');
  });

  test('table «двигун × рік» is in the HTML of /calculator and of the model page', async ({ request }) => {
    test.setTimeout(150_000);
    await expect(async () => {
      for (const path of ['/calculator', '/prigon/e2e-toyota-camry']) {
        expect(await (await request.get(path)).text(), path).toContain('data-testid="price-table"');
      }
    }).toPass({ timeout: 120_000, intervals: [5_000] });
  });
});

test.describe('robots: policy for AI bots (12.3), without a browser', () => {
  const common = { allow: ['/'], disallow: ['/me/'] };

  test('without settings - only the * rule', async () => {
    const { buildRobotsRules } = await import('../lib/robots-rules');
    for (const value of [undefined, '', 'yes']) {
      expect(buildRobotsRules(common, { search: value, training: value })).toEqual([{ userAgent: '*', ...common }]);
    }
  });

  test('allow repeats the closed sections, disallow closes everything; categories are independent', async () => {
    const { buildRobotsRules, SEARCH_AGENTS, TRAINING_AGENTS } = await import('../lib/robots-rules');
    const rules = buildRobotsRules(common, { search: 'allow', training: 'disallow' });
    expect(rules.slice(1)).toEqual([
      { userAgent: SEARCH_AGENTS, ...common },
      { userAgent: TRAINING_AGENTS, disallow: '/' },
    ]);
  });
});

test.describe('SEO: /llms.txt (12.5)', () => {
  test('published models and the calculator are present; drafts, API schemas and PII are not', async ({ request }) => {
    test.setTimeout(90_000);
    await expect(async () => {
      const res = await request.get('/llms.txt');
      expect(res.status()).toBe(200);
      expect(res.headers()['content-type']).toContain('text/plain');
      expect(await res.text()).toContain('/prigon/e2e-toyota-camry');
    }).toPass({ timeout: 70_000, intervals: [5_000] });
    const text = await (await request.get('/llms.txt')).text();
    expect(text).toContain('/calculator');
    expect(text).toContain('/api/v1/pricing/calculate/?');
    expect(text).not.toContain('e2e-draft');
    expect(text).not.toContain('/api/schema/');
    expect(text).not.toContain('@e2e.test');
  });

  test('without a browser: the API schema only when public; empty sections are not output', async () => {
    const { buildLlmsTxt } = await import('../lib/llms');
    const base = {
      siteUrl: 'https://example.test/', apiUrl: 'https://example.test', landings: [], howItWorks: false,
      faq: [], customsTitle: null, apiDocsPublic: false,
    };
    const closed = buildLlmsTxt(base);
    expect(closed).not.toContain('/api/schema/');
    expect(closed).not.toMatch(/## (Пригон|Як це працює|Часті)/);
    expect(closed).toContain('(https://example.test/calculator)');
    expect(buildLlmsTxt({ ...base, apiDocsPublic: true })).toContain('https://example.test/api/schema/');
  });
});

test.describe('metrics of agent traffic (12.6), without a browser', () => {
  test('AI bots by User-Agent, transitions by Referer or utm_source, the rest is not counted', async () => {
    const { agentSegment } = await import('../lib/agent-traffic');
    const browser = 'Mozilla/5.0 (Windows NT 10.0) Chrome/130';
    expect(agentSegment('Mozilla/5.0 (compatible; GPTBot/1.2)', '', '')).toBe('ai_bot_visit');
    expect(agentSegment('PerplexityBot/1.0', 'https://chatgpt.com/', '')).toBe('ai_bot_visit');
    expect(agentSegment(browser, 'https://chatgpt.com/', '')).toBe('ai_referral');
    expect(agentSegment(browser, 'https://www.perplexity.ai/search', '')).toBe('ai_referral');
    expect(agentSegment(browser, '', 'chatgpt.com')).toBe('ai_referral');
    expect(agentSegment(browser, 'https://notchatgpt.com/?q=chatgpt.com', 'google')).toBeNull();
    expect(agentSegment(browser, 'not a url', '')).toBeNull();
    expect(agentSegment(browser, 'https://chatgpt.com.evil.test/', 'chatgpt.com.evil.test')).toBeNull();
  });

  test('each agent from the robots.txt policy is counted as an AI bot', async () => {
    const { agentSegment } = await import('../lib/agent-traffic');
    const { SEARCH_AGENTS, TRAINING_AGENTS } = await import('../lib/robots-rules');
    for (const name of [...SEARCH_AGENTS, ...TRAINING_AGENTS]) {
      expect(agentSegment(`Mozilla/5.0 (compatible; ${name}/1.0)`, '', '')).toBe('ai_bot_visit');
    }
  });

  test('only the HTML page request is counted', async () => {
    const { isPageView } = await import('../lib/agent-traffic');
    expect(isPageView('GET', '/calculator', null)).toBe(true);
    expect(isPageView('GET', '/calculator', 'document')).toBe(true);
    expect(isPageView('GET', '/calculator', 'empty')).toBe(false);
    expect(isPageView('HEAD', '/calculator', null)).toBe(false);
    expect(isPageView('GET', '/calculator/opengraph-image', null)).toBe(false);
    for (const icon of ['/icon', '/icon1', '/apple-icon']) expect(isPageView('GET', icon, null)).toBe(false);
  });

  test('a counter failure does not throw an exception and is logged once', async () => {
    const { sendAgentVisit } = await import('../lib/agent-counter');
    const { fetch: realFetch } = globalThis;
    const { warn: realWarn } = console;
    const logged: string[] = [];
    let status = 403;
    globalThis.fetch = async () => new Response(null, { status });
    console.warn = (message: string) => { logged.push(message); };
    try {
      const send = () => sendAgentVisit('http://backend.test', 'key', 'ai_referral');
      await send();
      await send();
      expect(logged).toEqual(['agent traffic counter failed: HTTP 403']);
      status = 204;
      await send();
      globalThis.fetch = async () => { throw new TypeError('network'); };
      await send();
      expect(logged).toHaveLength(2);
    } finally {
      globalThis.fetch = realFetch;
      console.warn = realWarn;
    }
  });
});
