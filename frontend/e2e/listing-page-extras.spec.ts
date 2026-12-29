/**
 * E2E: the extras of a private ad page (9.10): similar ads, share controls, full-screen gallery and
 * «recently viewed» (ids in localStorage only, and only after «Прийняти всі»).
 * Data: e2e_seed `Lifecycle LcSimilar` and `LcSoldFresh`.
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';

test.use({ storageState: { cookies: [], origins: [] } });

async function adId(request: APIRequestContext, make: string, model: string): Promise<number> {
  const res = await request.get(`/api/v1/local/listings/?make=${make}&page_size=100`);
  expect(res.status()).toBe(200);
  const ad = (await res.json()).results.find((l: { model: string }) => l.model === model);
  expect(ad, `${make} ${model} from e2e_seed`).toBeTruthy();
  return ad.id;
}

async function openAd(page: Page, id: number) {
  await page.goto(`/local/${id}`);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
}

test.describe('9.10: similar ads', () => {
  test('an active ad shows other ads of the make, not itself', async ({ page }) => {
    const id = await adId(page.request, 'Lifecycle', 'LcSimilar');
    await openAd(page, id);
    const block = page.getByTestId('similar-listings');
    await expect(block.locator('article').first()).toBeVisible();
    await expect(block.locator(`a[href="/local/${id}"]`)).toHaveCount(0);
  });
});

test.describe('9.10: share', () => {
  /** Headless browsers differ in Web Share and clipboard support: both are replaced and record the call. */
  async function stubSharing(page: Page, withShareSheet: boolean) {
    await page.addInitScript((sheet) => {
      const seen = window as unknown as { shared: unknown };
      Object.defineProperty(navigator, 'share', {
        configurable: true,
        // Like a real browser: refused until the tap is finished.
        value: sheet ? async (data: unknown) => {
          if (window.event?.type !== 'click') throw new DOMException('no user activation', 'NotAllowedError');
          seen.shared = data;
        } : undefined,
      });
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText: async (text: string) => { seen.shared = text; } },
      });
    }, withShareSheet);
  }
  const shared = (page: Page) => page.evaluate(() => (window as unknown as { shared: unknown }).shared);

  test('the system sheet gets the clean address of the ad @mobile', async ({ page }) => {
    await stubSharing(page, true);
    const id = await adId(page.request, 'Lifecycle', 'LcSimilar');
    await page.goto(`/local/${id}?utm_source=secret`);
    await page.getByTestId('share-listing').getByRole('button', { name: 'Поділитися' }).click();
    await expect(page.getByRole('menu')).toHaveCount(0);
    await expect.poll(() => shared(page)).toMatchObject({ url: expect.stringMatching(new RegExp(`/local/${id}$`)) });
  });

  test('without a system sheet a menu offers Telegram, Viber and the link to copy', async ({ page }) => {
    await stubSharing(page, false);
    const id = await adId(page.request, 'Lifecycle', 'LcSimilar');
    await openAd(page, id);
    const block = page.getByTestId('share-listing');
    await expect(page.getByRole('link', { name: 'Viber' })).toHaveCount(0); // one button until it is pressed
    await block.getByRole('button', { name: 'Поділитися' }).click();
    const path = encodeURIComponent(`/local/${id}`);
    await expect(page.getByRole('menuitem', { name: 'Telegram' }))
      .toHaveAttribute('href', new RegExp(`^https://t\\.me/share/url\\?url=[^&]*${path}&text=`));
    await expect(page.getByRole('menuitem', { name: 'Viber' }))
      .toHaveAttribute('href', new RegExp(`^viber://forward\\?text=.*${path}$`));
    await page.getByRole('menuitem', { name: 'Скопіювати посилання' }).click();
    await expect(block.getByRole('status')).toHaveText('Посилання скопійовано.');
    expect(await shared(page)).toMatch(new RegExp(`^https?://[^?#]+/local/${id}$`));
  });
});

test.describe('9.10: full-screen gallery', () => {
  test('opens from the photo, Escape closes it and returns the focus @mobile', async ({ page }) => {
    const id = await adId(page.request, 'Lifecycle', 'LcSimilar');
    await openAd(page, id);
    const opener = page.getByRole('button', { name: 'Відкрити фото на весь екран' });
    await opener.click();
    const viewer = page.getByTestId('photo-viewer');
    await expect(viewer).toBeVisible();
    const close = viewer.getByRole('button', { name: 'Закрити' });
    const box = await close.boundingBox();
    expect(Math.min(box!.width, box!.height)).toBeGreaterThanOrEqual(44);
    await page.keyboard.press('Escape');
    await expect(viewer).toHaveCount(0);
    await expect(opener).toBeFocused();
    await opener.click();
    await close.click();
    await expect(viewer).toHaveCount(0);
  });

  test('arrows move between photos and wrap around', async ({ page }) => {
    await openAd(page, await adId(page.request, 'Lifecycle', 'LcSimilar'));
    await page.getByRole('button', { name: 'Відкрити фото на весь екран' }).click();
    const counter = page.getByTestId('photo-counter');
    await expect(counter).toHaveText('1 з 2');
    await page.keyboard.press('ArrowRight');
    await expect(counter).toHaveText('2 з 2');
    await page.keyboard.press('ArrowLeft');
    await page.keyboard.press('ArrowLeft');
    await expect(counter).toHaveText('2 з 2');
  });
});

test.describe('9.10: swiping the photos', () => {
  // A swipe ends as a scroll of the strip to the next photo.
  const swipe = (strip: Locator) => strip.evaluate((el) => { el.scrollLeft = el.clientWidth; });

  test('on the page and on the full screen the current photo follows the finger @mobile', async ({ page }) => {
    await openAd(page, await adId(page.request, 'Lifecycle', 'LcSimilar'));
    await swipe(page.getByTestId('gallery-strip'));
    await expect(page.getByRole('button', { name: /^Фото 2 з 2/ })).toHaveAttribute('aria-current', 'true');

    await page.getByRole('button', { name: 'Відкрити фото на весь екран' }).click();
    const counter = page.getByTestId('photo-counter');
    await expect(counter).toHaveText('2 з 2');
    const viewer = page.getByTestId('photo-viewer');
    await viewer.getByRole('button', { name: 'Наступне фото' }).click();
    await expect(counter).toHaveText('1 з 2');
    await swipe(page.getByTestId('photo-viewer-strip'));
    await expect(counter).toHaveText('2 з 2');
  });
});

test.describe('9.10: recently viewed', () => {
  const KEY = 'recently_viewed_listings';
  const stored = (page: Page) => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? '[]'), KEY);
  // the fixtures answer the banner with «Лише необхідні»; this later script wins on every navigation
  const acceptAll = (page: Page) => page.addInitScript(() => localStorage.setItem('cookie_consent', 'all'));

  test('shows ads seen before, not the current one, and drops those no longer for sale', async ({ page }) => {
    await acceptAll(page);
    const first = await adId(page.request, 'Skoda', 'Octavia');
    const second = await adId(page.request, 'Lifecycle', 'LcSimilar');
    const gone = 999999999;
    await openAd(page, first);
    await expect(page.getByTestId('recently-viewed')).toHaveCount(0);
    await expect.poll(() => stored(page)).toEqual([first]);
    await page.evaluate(([key, ids]) => localStorage.setItem(key as string, JSON.stringify(ids)), [KEY, [first, gone]]);

    const lookups: string[] = [];
    page.on('request', (r) => { if (r.url().includes('/local/listings/?ids=')) lookups.push(r.url()); });
    await openAd(page, second);
    const block = page.getByTestId('recently-viewed');
    await expect(block.locator(`a[href="/local/${first}"]`)).toBeVisible();
    await expect(block.locator(`a[href="/local/${second}"]`)).toHaveCount(0);
    await expect.poll(() => stored(page)).toEqual([second, first]);
    expect(lookups).toHaveLength(1);
  });

  test('with necessary cookies only nothing is stored and there is no block', async ({ page }) => {
    const first = await adId(page.request, 'Skoda', 'Octavia');
    const second = await adId(page.request, 'Lifecycle', 'LcSimilar');
    await openAd(page, first);
    await expectNoRequest(page, (r) => r.url().includes('/local/listings/?ids='), async () => {
      await openAd(page, second);
    });
    await expect(page.getByTestId('recently-viewed')).toHaveCount(0);
    expect(await stored(page)).toEqual([]);
  });

  test.describe('consent given and taken back by hand', () => {
    test.use({ cookieBanner: true });

    test('«Прийняти всі» starts the history, «Лише необхідні» erases it', async ({ page }) => {
      const id = await adId(page.request, 'Lifecycle', 'LcSimilar');
      await openAd(page, id);
      await page.getByRole('button', { name: 'Прийняти всі' }).click();
      await expect.poll(() => stored(page)).toEqual([id]);
      await page.goto('/cookies');
      await page.getByRole('main').getByRole('button', { name: 'Лише необхідні' }).click();
      await expect.poll(() => stored(page)).toEqual([]);
    });
  });

  test('the page works when the browser blocks storage', async ({ page }) => {
    await page.addInitScript(() => {
      Object.defineProperty(window, 'localStorage', {
        configurable: true,
        get() { throw new DOMException('blocked', 'SecurityError'); },
      });
    });
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await openAd(page, await adId(page.request, 'Lifecycle', 'LcSimilar'));
    await expect(page.getByTestId('share-listing')).toBeVisible();
    await expect(page.getByTestId('recently-viewed')).toHaveCount(0);
    expect(errors).toEqual([]);
  });
});

test.describe('9.86: crash-test stars', () => {
  const RATING = {
    overall: 5, front: 4, side: null, rollover: 4, tested: '2018 Toyota Camry 4 DR FWD',
    url: 'https://www.nhtsa.gov/vehicle/2018/TOYOTA/CAMRY',
  };

  test('the block appears when the worker has the answer', async ({ page }) => {
    let asked = 0;
    await page.clock.install();
    await page.route('**/api/v1/vehicles/safety-rating/**', (route) => {
      asked += 1;
      return route.fulfill({ json: asked === 1 ? { rating: null, pending: true } : { rating: RATING, pending: false } });
    });
    await openAd(page, await adId(page.request, 'Lifecycle', 'LcSimilar'));
    await expect.poll(() => asked).toBe(1);
    const block = page.getByTestId('safety-rating');
    await expect(block).toHaveCount(0);
    await page.clock.fastForward(10_000);
    await expect(block.getByRole('heading')).toContainText('5 з 5');
    await expect(block.getByRole('term')).toHaveText(['Лобове зіткнення', 'Стійкість до перекидання']);
  });
});

test('9.84: recalls name the system in Ukrainian, an unknown one stays as NHTSA wrote it', async ({ page }) => {
  const recall = (campaign: string, component: string) => (
    { campaign, component, summary: '', report_date: '2020-11-04', url: 'https://www.nhtsa.gov/recalls' });
  await page.route('**/api/v1/vehicles/recalls/**', (route) => route.fulfill({ json: { count: 3, results: [
    recall('20V1', 'FUEL SYSTEM, GASOLINE:DELIVERY:FUEL PUMP'), recall('20V2', 'UNKNOWN OR OTHER'), recall('20V3', 'NEW SYSTEM:PART'),
  ] } }));
  await openAd(page, await adId(page.request, 'Lifecycle', 'LcSimilar'));
  const rows = page.getByTestId('recalls-block').getByRole('listitem');
  await expect(rows).toContainText(['Паливна система (бензин)', 'Без вказаного вузла', 'NEW SYSTEM']);
});

test('9.84: a shared calculation that is gone says so in the heading', async ({ page }) => {
  await page.goto('/shared-calculation#no-such-link');
  await expect(page.getByRole('heading', { level: 1, name: 'Розрахунок не знайдено' })).toBeVisible();
});
