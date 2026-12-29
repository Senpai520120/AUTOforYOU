/**
 * E2E: 9.8 live filters of /ua. Which ads match is covered by Django tests; here when a request goes out, what
 * stays in the fields and the history, and what the person is told.
 */
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

type Flags = { c2c_enabled: boolean; c2c_public_posting_enabled: boolean };
let flags: Flags;

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const res = await ctx.get('/api/v1/site-settings/');
  expect(res.status()).toBe(200);
  flags = await res.json();
  await ctx.dispose();
});

test.describe('Live filters /ua (9.8)', () => {
  test.use({ storageState: { cookies: [], origins: [] } });
  test.beforeEach(async ({ page }) => {
    test.skip(!flags.c2c_enabled, 'C2C вимкнено (E2E_C2C=off)');
    await page.setViewportSize({ width: 1280, height: 900 });
  });

  test('success: typing - one request after a pause, focus stays in place; a choice - immediately and a history step', async ({ page }) => {
    await page.goto('/ua');
    const searched: string[] = [];
    page.on('request', (r) => {
      const url = new URL(r.url());
      if (url.pathname === '/ua' && url.searchParams.has('search')) searched.push(url.searchParams.get('search')!);
    });
    const search = page.getByLabel('Пошук', { exact: true });
    await search.pressSequentially('Renault', { delay: 60 });
    await expect(page).toHaveURL(/search=Renault/);
    await expect(search).toHaveValue('Renault');
    await expect(search).toBeFocused();
    expect(new Set(searched)).toEqual(new Set(['Renault']));
    await expect(page.getByRole('status').filter({ hasText: 'Знайдено' })).toHaveText(/Знайдено \d+ оголошен/);

    await page.getByRole('button', { name: /^Більше фільтрів/ }).click();
    await page.getByLabel('Розмитнення').selectOption('true');
    await expect(page).toHaveURL(/customs_cleared=true/);
    await page.goBack();
    // the typed word replaced the entry, the choice added one
    await expect(page).toHaveURL((url) => url.searchParams.get('search') === 'Renault' && !url.searchParams.has('customs_cleared'));
    await expect(page.getByLabel('Розмитнення')).toHaveValue('');
  });

  test('success: text typed during a slow response is not lost, results are dimmed', async ({ page }) => {
    await page.goto('/ua');
    await page.route((url) => url.pathname === '/ua' && url.searchParams.has('search'), async (route) => {
      await new Promise((done) => setTimeout(done, SLOW_ANSWER_MS));
      await route.continue();
    });
    const search = page.getByLabel('Пошук', { exact: true });
    await search.fill('Ren');
    await expect(page.locator('[data-pending]')).toBeVisible();
    await search.pressSequentially('ault');
    await expect(page).toHaveURL(/search=Renault/);
    await expect(search).toHaveValue('Renault');
    await expect(page.locator('[data-pending]')).toHaveCount(0);
  });

  test('bypass: an unfinished number is not sent by itself', async ({ page }) => {
    await page.goto('/ua');
    await expectNoRequest(
      page,
      (r) => new URL(r.url()).searchParams.has('price_min'),
      async () => {
        await page.getByLabel('Ціна від', { exact: true }).fill('12 5о');
        await page.getByLabel('Ціна від', { exact: true }).blur();
      },
    );
  });
});

/** Longer than the pause of typing, so the second half of the word is typed while the first is still asked. */
const SLOW_ANSWER_MS = 2000;

test.describe('Account list pagination: «Показати ще» (9.40)', () => {
  test.use({ storageState: storageStatePath('buyer') });
  test.beforeEach(async () => {
    test.skip(!(flags.c2c_enabled && flags.c2c_public_posting_enabled), 'C2C-соціалка вимкнена');
  });

  const deal = (id: number) => ({
    id, listing: { id, make: 'Skoda', model: `E2E ${id}`, year: 2018 },
    seller: { id: 999_999, display_name: '[E2E] Продавець' }, buyer: { id: 2, display_name: '[E2E] Покупець' },
    status: 'cancelled', created_at: '2026-01-01T00:00:00Z', confirmed_at: null, review: null,
  });

  test('success and error: the second page is appended, a failure does not remove what is shown', async ({ page, api }) => {
    const profile = await (await (await api('buyer')).get('/api/v1/auth/profile/')).json();
    const row = (id: number) => ({ ...deal(id), buyer: { id: profile.id, display_name: '[E2E] Покупець' } });
    let broken = true;
    await page.route('**/api/v1/deals/?page=*', (route) => {
      const second = route.request().url().endsWith('page=2');
      if (second && broken) return route.fulfill({ status: 500, body: 'x' });
      return route.fulfill({
        json: { count: 2, next: second ? null : 'next', previous: null, results: [row(second ? 2 : 1)] },
      });
    });
    await page.goto('/me/deals');
    const more = page.getByRole('button', { name: 'Показати ще' });
    await more.click();
    await expect(page.getByRole('main').getByRole('alert')).toBeVisible();
    await expect(page.getByRole('link', { name: /E2E 1 / })).toBeVisible();

    broken = false;
    await more.click();
    await expect(page.getByRole('link', { name: /E2E 2 / })).toBeVisible();
    await expect(more).toHaveCount(0);
  });
});
