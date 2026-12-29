/**
 * E2E (9.21): the public page of a verified dealer and its cabinet. Visibility, moderation, the slug and the
 * phone limits are covered by Django tests; here - the ways a person takes.
 */
import { test, expect, storageStatePath } from './fixtures';

const SLUG = 'e2e-avtosalon'; // users/management/commands/e2e_seed.py
const NAME = '[E2E] Автосалон';

test.describe('Dealership page', () => {
  test.beforeEach(async ({ request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
  });

  test('visitor sees the dealership, its cars and the markup without phone @mobile', async ({ page }) => {
    await page.goto(`/dealers/${SLUG}`);
    await expect(page.getByRole('heading', { level: 1, name: NAME })).toBeVisible();
    await expect(page.getByTestId('dealer-profile').getByTestId('verified-dealer')).toBeVisible();
    await expect(page.getByRole('heading', { level: 2, name: 'Авто в наявності' })).toBeVisible();
    await expect(page.locator('meta[name="robots"][content*="noindex"]')).toHaveCount(0);
    const markup = await page.locator('script[type="application/ld+json"]').allTextContents();
    const dealer = markup.map(text => JSON.parse(text)).find(item => item['@type'] === 'AutoDealer');
    expect(Object.keys(dealer).sort()).toEqual(['@context', '@type', 'address', 'name']);
    await expect.poll(() => page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )).toBeLessThanOrEqual(0);
  });

  test('from a dealer listing one can go to the dealership page', async ({ page, request }) => {
    const found = await (await request.get(`/api/v1/local/dealers/${SLUG}/`)).json();
    await page.goto(`/local/${found.listings.results[0].id}`);
    await page.getByTestId('seller-block').getByRole('link', { name: 'Сторінка автосалону' }).click();
    await expect(page).toHaveURL(`/dealers/${SLUG}`);
  });

  test('unknown address — 404', async ({ page }) => {
    const response = await page.goto('/dealers/e2e-nema-takoho');
    expect(response?.status()).toBe(404);
  });

  test.describe('dealer', () => {
    test.use({ storageState: storageStatePath('dealer') });

    test('saves the page from the cabinet; a phone number in the text is not accepted @mobile', async ({ page }) => {
      await page.goto('/me/dealer-page');
      await expect(page.getByTestId('dealer-page-status')).toContainText('опубліковано');
      // Unchanged values: the page stays published for the other tests.
      await page.getByRole('button', { name: 'Зберегти' }).click();
      await expect(page.getByRole('status').filter({ hasText: 'Збережено' })).toBeVisible();
      await page.getByRole('textbox', { name: 'Опис' }).fill('Дзвоніть 067 123 45 67');
      await page.getByRole('button', { name: 'Зберегти' }).click();
      await expect(page.getByRole('main').getByRole('alert')).toContainText('телефон');
      await expect(page.getByTestId('dealer-page-status')).toContainText('опубліковано');
    });
  });

  test.describe('not a dealer', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('the cabinet page is unavailable', async ({ page }) => {
      await page.goto('/me/dealer-page');
      await expect(page.getByText('Сторінка доступна перевіреним дилерам')).toBeVisible();
      await expect(page.getByRole('button', { name: 'Зберегти' })).toHaveCount(0);
    });
  });
});
