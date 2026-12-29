/**
 * E2E (9.12): the draft of a new listing and the «Архів» section of the cabinet.
 * The draft is kept only after «Прийняти всі», so the tests set the choice themselves.
 */
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { e2ePassword } from './helpers/password';

const DESCRIPTION = '[E2E] Чернетка оголошення';
const DAY_MS = 86_400_000;

async function openWithConsent(page: Page, level: 'all' | 'necessary') {
  await page.goto('/local/new');
  await page.evaluate((value) => window.localStorage.setItem('cookie_consent', value), level);
  await page.reload();
}

const description = (page: Page) => page.getByRole('textbox', { name: /^Опис/ });

const draftKeys = (page: Page) =>
  page.evaluate(() => Object.keys(window.localStorage).filter((key) => key.startsWith('listing_draft:')));

test.describe('Listing draft', () => {
  // No init script: it would put «necessary» back on every reload.
  test.use({ storageState: storageStatePath('seller'), cookieBanner: true });

  test.beforeEach(async ({ request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
  });

  test('success: after closing the page the draft can be continued', async ({ page }) => {
    await openWithConsent(page, 'all');
    await description(page).fill(DESCRIPTION);
    await page.goto('/');
    await page.goto('/local/new');
    await page.getByRole('button', { name: 'Продовжити чернетку' }).click();
    await expect(description(page)).toHaveValue(DESCRIPTION);
  });

  test('success: «Почати заново» erases the draft', async ({ page }) => {
    await openWithConsent(page, 'all');
    await description(page).fill(DESCRIPTION);
    await page.reload();
    await page.getByRole('button', { name: 'Почати заново' }).click();
    await expect(description(page)).toHaveValue('');
    expect(await draftKeys(page)).toEqual([]);
  });

  test('bypass: «Лише необхідні» — nothing is saved, the form says so', async ({ page }) => {
    await openWithConsent(page, 'necessary');
    await description(page).fill(DESCRIPTION);
    await expect(page.getByTestId('draft-consent-note')).toBeVisible();
    expect(await draftKeys(page)).toEqual([]);
  });

  test('bypass: another account\'s draft is not shown and is erased', async ({ page }) => {
    await openWithConsent(page, 'all');
    await page.evaluate((text) => window.localStorage.setItem(
      'listing_draft:999999', JSON.stringify({ savedAt: Date.now(), fields: { description: text } }),
    ), DESCRIPTION);
    await page.reload();
    await expect(description(page)).toHaveValue('');
    await expect(page.getByTestId('draft-choice')).toHaveCount(0);
    expect(await draftKeys(page)).toEqual([]);
  });
});

test.describe('The draft is erased', () => {
  // An own sign-in: a logout revokes the session, the shared storageState would stop working for other specs.
  test.use({ storageState: { cookies: [], origins: [] }, cookieBanner: true });

  const putDraft = (page: Page, savedAt: number) => page.evaluate(([at, text]) => {
    window.localStorage.setItem('cookie_consent', 'all');
    window.localStorage.setItem('listing_draft:999999', JSON.stringify({ savedAt: at, fields: { description: text } }));
  }, [savedAt, DESCRIPTION] as const);

  test('success: older than 7 days — on any page and without login, a fresh one stays', async ({ page }) => {
    await page.goto('/cookies');
    await putDraft(page, Date.now() - 6 * DAY_MS);
    await page.reload();
    await expect(page.getByRole('banner').getByRole('link', { name: 'Увійти' })).toBeVisible();
    expect(await draftKeys(page)).toEqual(['listing_draft:999999']);

    await putDraft(page, Date.now() - 8 * DAY_MS);
    await page.reload();
    await expect.poll(() => draftKeys(page)).toEqual([]);
  });

  for (const choice of ['Лише необхідні', 'Відкликати згоду']) {
    test(`успіх: після «${choice}» на сторінці cookie`, async ({ page }) => {
      await page.goto('/cookies');
      await putDraft(page, Date.now());
      await page.reload();
      await page.getByRole('main').getByRole('button', { name: choice }).click();
      await expect.poll(() => draftKeys(page)).toEqual([]);
    });
  }

  test('success: after logging out of the account', async ({ page, header, request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
    const login = await page.request.post('/api/v1/auth/token/', {
      data: { email: 'seller@e2e.test', password: e2ePassword() },
    });
    expect(login.status()).toBe(200);
    await openWithConsent(page, 'all');
    await description(page).fill(DESCRIPTION);
    await expect.poll(() => draftKeys(page)).toHaveLength(1);
    await header.logout();
    // The sign-out reloads the site: the storage can be read only when the new page is there.
    await page.waitForURL((url) => url.pathname === '/');
    await expect.poll(() => draftKeys(page)).toEqual([]);
  });
});

test.describe('"My listings": archive', () => {
  test.use({ storageState: storageStatePath('lifecycle') });

  const row = (id: number, status: string, model: string, canRenew: boolean) => ({
    id, make: 'Mock', model, year: 2020, price: '1000.00', currency: 'USD', mileage_km: 1,
    city_name: 'Київ', region_name: 'Київська', status, expires_at: null, promoted_until: null,
    rejection_reason: '', created_at: new Date().toISOString(), images: [], can_renew: canRenew,
  });

  test('success: sold, completed and deleted — separately, only the allowed actions', async ({ page, request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
    const rows = {
      current: [row(8101, 'active', 'Current', false)],
      archive: [row(8102, 'sold', 'Sold', false), row(8103, 'expired', 'Expired', true),
        row(8104, 'deleted', 'Deleted', false)],
    };
    await page.route('**/api/v1/local/my-listings/?section=*', (route) => {
      const section = new URL(route.request().url()).searchParams.get('section') as keyof typeof rows;
      return route.fulfill({ json: { count: rows[section].length, next: null, previous: null, results: rows[section] } });
    });
    const card = (model: string) => page.locator('div.rounded-xl', { hasText: `Mock ${model} 2020` });

    await page.goto('/me/local-listings');
    await expect(card('Current')).toBeVisible();
    await expect(card('Sold')).toHaveCount(0);

    await page.getByRole('tab', { name: 'Архів' }).click();
    await expect(card('Deleted').getByText('Видалено', { exact: true })).toBeVisible();
    await expect(card('Current')).toHaveCount(0);
    await expect(card('Expired').getByRole('button', { name: 'Продовжити безкоштовно' })).toBeVisible();
    for (const model of ['Sold', 'Deleted']) {
      await expect(card(model).getByRole('button')).toHaveCount(0);
    }
    await expect(card('Deleted').getByRole('link')).toHaveCount(0);
  });
});
