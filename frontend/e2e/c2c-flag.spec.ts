/**
 * E2E: flags of the section «Оголошення по Україні» (task 6.7).
 *
 * The Playwright stack starts with one set of env, and server requests of Next cannot be replaced via
 * page.route. So the mode is read from GET /api/v1/site-settings/, and blocks of other modes are skipped via
 * test.skip with a reason. The default stack is WAVE-2 (.env.e2e.example: both flags and payments on), so
 * that
 * the specs of posting, messaging, deals and favorites work. The modes off and seeding in this file are run
 * on
 * a separate stack (see .env.e2e.example); the backend side of both modes is covered by Django tests
 * (core/tests_c2c_flag.py, local_listings/tests_posting.py).
 */
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

type Mode = 'off' | 'seeding' | 'full';
type Flags = { c2c_enabled: boolean; c2c_public_posting_enabled: boolean; payments_enabled: boolean };

const SOON = 'Авто в Україні — незабаром';
const POSTING_SOON = 'Подача оголошень скоро відкриється';
const GUEST = { cookies: [], origins: [] };

let flags: Flags;
let mode: Mode;
let listingId: number | null = null;

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const res = await ctx.get('/api/v1/site-settings/');
  expect(res.status()).toBe(200);
  flags = await res.json();
  mode = !flags.c2c_enabled ? 'off' : flags.c2c_public_posting_enabled ? 'full' : 'seeding';
  if (flags.c2c_enabled) {
    const list = await ctx.get('/api/v1/local/listings/');
    expect(list.status()).toBe(200);
    const body = await list.json();
    listingId = body.results?.[0]?.id ?? null;
  }
  await ctx.dispose();
});

test.describe('site-settings: C2C flags', () => {
  test('response contains three boolean flags @smoke', async ({ request }) => {
    const body = await (await request.get('/api/v1/site-settings/')).json();
    for (const key of ['c2c_enabled', 'c2c_public_posting_enabled', 'payments_enabled']) {
      expect(typeof body[key], key).toBe('boolean');
    }
  });

  test('LiqPay callback is not closed by the flags (not 404)', async ({ request }) => {
    const res = await request.post('/api/v1/payments/liqpay/callback/', { data: { data: 'x', signature: 'bad' } });
    expect(res.status()).not.toBe(404);
  });
});

test.describe('Section disabled (C2C off)', () => {
  test.beforeEach(() => {
    test.skip(mode !== 'off', `стек в режиме "${mode}", блок только для C2C_ENABLED=false`);
  });
  test.use({ storageState: GUEST });

  test('header and home page without C2C items @smoke', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('button', { name: 'Порахувати вартість' })).toBeVisible();
    await expect(page.getByRole('banner').locator('a[href="/ua"]')).toHaveCount(0);
    await expect(page.locator('main a[href="/ua"]')).toHaveCount(0);
  });

  test('13.8: the "soon" card leads to Telegram; without Telegram there is no card', async ({ page }) => {
    const s = await (await page.request.get('/api/v1/site-settings/')).json();
    const href = s.telegram_channel_url || (s.telegram_bot_username && `https://t.me/${s.telegram_bot_username}`);
    await page.goto('/');
    await expect(page.getByRole('link', { name: /^Імпорт з аукціонів США/ })).toBeVisible();
    const card = page.getByTestId('home-ua-soon');
    if (!href) {
      await expect(card).toHaveCount(0);
      await expect(page.getByText('незабаром')).toHaveCount(0);
      return;
    }
    await expect(card).toHaveAttribute('href', href);
    await page.context().route('https://t.me/**', r => r.abort());
    const metric = page.waitForRequest(r => r.url().includes('/metrics/') && (r.postData() ?? '').includes('telegram_click'));
    await card.click();
    await metric;
  });

  for (const path of ['/ua', '/local/1', '/local/new', '/local/1/edit', '/me/deals', '/me/local-listings', '/me/saved-searches', '/me/messages']) {
    test(`${path} → «Скоро» с noindex и ссылкой на калькулятор`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole('heading', { name: SOON })).toBeVisible();
      await expect(page.getByRole('link', { name: 'Перейти до калькулятора' })).toHaveAttribute('href', '/calculator');
      await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', 'noindex, nofollow');
    });
  }

  test('13.9: /sell does not lead to a closed form', async ({ page }) => {
    await page.goto('/sell');
    await expect(page.getByText('Подача оголошень скоро відкриється')).toBeVisible();
    await expect(page.locator('main a[href="/local/new"]')).toHaveCount(0);
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', 'noindex, follow');
    expect(await (await page.request.get('/sitemap.xml')).text()).not.toContain('/sell<');
  });

  test('sitemap without /ua and /local/, robots closes /ua', async ({ request }) => {
    const sitemap = await (await request.get('/sitemap.xml')).text();
    expect(sitemap).not.toContain('/ua');
    expect(sitemap).not.toContain('/local/');
    const robots = await (await request.get('/robots.txt')).text();
    expect(robots).toContain('Disallow: /ua');
    expect(robots).toContain('Disallow: /local/');
  });

  test('API closed: local, messages, payments → 404', async ({ request }) => {
    expect((await request.get('/api/v1/local/listings/')).status()).toBe(404);
    expect((await request.get('/api/v1/messages/conversations/')).status()).toBe(404);
    expect((await request.post('/api/v1/payments/liqpay/checkout/', { data: {} })).status()).toBe(404);
  });

  test('calculator works', async ({ page }) => {
    const resp = await page.goto('/calculator');
    expect(resp?.status()).toBe(200);
  });

  test.describe('375 px', () => {
    test.use({ viewport: { width: 375, height: 800 } });
    test('"Coming soon" page without horizontal scroll @mobile', async ({ page }) => {
      await page.goto('/ua');
      await expect(page.getByRole('heading', { name: SOON })).toBeVisible();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow).toBeLessThanOrEqual(0);
    });
  });
});

test.describe('Seed (C2C on, posting closed)', () => {
  test.beforeEach(() => {
    test.skip(mode !== 'seeding', `стек в режиме "${mode}", блок только для C2C_ENABLED=true + C2C_PUBLIC_POSTING_ENABLED=false`);
  });

  test.describe('guest', () => {
    test.use({ storageState: GUEST });

    test('/ua: catalog visible, buttons «Подати оголошення» and «Зберегти пошук» absent @smoke', async ({ page }) => {
      await page.goto('/ua?make=Skoda');
      await expect(page.getByRole('heading', { name: 'Авто в Україні' })).toBeVisible();
      await expect(page.getByRole('link', { name: /Подати оголошення/ })).toHaveCount(0);
      await expect(page.getByRole('button', { name: /Зберегти пошук/ })).toHaveCount(0);
      await expect(page.getByRole('banner').locator('a[href="/ua"]')).toBeVisible();
    });

    test('card: guest sees «Показати телефон», no contact buttons', async ({ page }) => {
      test.skip(listingId === null, 'в каталоге нет объявлений (запустите e2e_seed)');
      await page.goto(`/local/${listingId}`);
      // 4.5a: a guest sees «Показати телефон» (captcha), there is no number in the markup.
      await expect(page.getByRole('button', { name: 'Показати телефон' })).toBeVisible();
      for (const name of [/Написати/, /Запропонувати угоду/, /Поскаржитися/]) {
        await expect(page.getByRole('button', { name })).toHaveCount(0);
        await expect(page.getByRole('link', { name })).toHaveCount(0);
      }
    });

    test('/local/new → redirect to login', async ({ page }) => {
      await page.goto('/local/new');
      await expect(page).toHaveURL(/\/login/);
    });

    test('sitemap contains /ua', async ({ request }) => {
      expect(await (await request.get('/sitemap.xml')).text()).toContain('/ua');
    });

    test('non-numeric price → clear error, not a crash', async ({ page }) => {
      const resp = await page.goto('/ua?price_min=abc');
      expect(resp?.status()).toBe(200);
      await expect(page.getByTestId('ua-filter-error')).toContainText('Некоректні параметри фільтра');
    });
  });

  test.describe('buyer', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('/local/new → «Подача оголошень скоро відкриється» with a link to the catalog', async ({ page }) => {
      await page.goto('/local/new');
      await expect(page.getByRole('heading', { name: POSTING_SOON })).toBeVisible();
      await expect(page.getByRole('link', { name: 'Перейти до каталогу' })).toHaveAttribute('href', '/ua');
      await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', 'noindex, nofollow');
    });

    test('no chat icon, polling of messages/unread-count is not performed', async ({ page }) => {
      await expectNoRequest(
        page,
        (r) => r.url().includes('/api/v1/messages/unread-count/'),
        async () => {
          await page.goto('/me');
          await expect(page.getByRole('main').getByRole('link', { name: 'Сповіщення' }).first()).toBeVisible();
        },
      );
      await expect(page.getByRole('banner').locator('a[href="/me/messages"]')).toHaveCount(0);
      await expect(page.locator('main a[href="/me/deals"]')).toHaveCount(0);
      await expect(page.locator('main a[href="/me/saved-searches"]')).toHaveCount(0);
    });

    test('API: posting 403, payment 404, correspondence 404', async ({ api }) => {
      const buyer = await api('buyer');
      const post = await buyer.post('/api/v1/local/listings/', { data: {} });
      expect(post.status()).toBe(403);
      expect(await post.json()).toEqual({ detail: 'Подача оголошень поки закрита' });
      expect((await buyer.post('/api/v1/payments/liqpay/checkout/', { data: {} })).status()).toBe(404);
      expect((await buyer.get('/api/v1/messages/conversations/')).status()).toBe(404);
    });

    test('photo upload from buyer → 403', async ({ api }) => {
      test.skip(listingId === null, 'в каталоге нет объявлений');
      const buyer = await api('buyer');
      const res = await buyer.post(`/api/v1/local/listings/${listingId}/images/`, {
        multipart: { image: { name: 'x.jpg', mimeType: 'image/jpeg', buffer: Buffer.from('x') } },
      });
      expect(res.status()).toBe(403);
    });

    test('logged-in user sees the «Показати телефон» button', async ({ page }) => {
      test.skip(listingId === null, 'в каталоге нет объявлений');
      await page.goto(`/local/${listingId}`);
      await expect(page.getByRole('button', { name: 'Показати телефон' })).toBeVisible();
    });
  });
});

test.describe('Full mode (WAVE-2: both flags on)', () => {
  test.beforeEach(() => {
    test.skip(mode !== 'full', `стек в режиме "${mode}", блок только для обоих флагов on`);
  });
  test.use({ storageState: GUEST });

  test('header has «Авто в Україні», /ua shows «Подати оголошення» @smoke', async ({ page }) => {
    await page.goto('/ua');
    await expect(page.getByRole('banner').getByRole('link', { name: 'Авто в Україні' })).toHaveAttribute('href', '/ua');
    await expect(page.getByRole('link', { name: /Подати оголошення/ })).toBeVisible();
  });

  test('sitemap contains /ua', async ({ request }) => {
    expect(await (await request.get('/sitemap.xml')).text()).toContain('/ua');
  });

  test('card: guest sees «Показати телефон»', async ({ page }) => {
    test.skip(listingId === null, 'в каталоге нет объявлений');
    await page.goto(`/local/${listingId}`);
    await expect(page.getByRole('button', { name: 'Показати телефон' })).toBeVisible();
  });
});
