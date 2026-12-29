/**
 * E2E (9.22): the dealer's own CSV file at an address. Downloading, matching and hiding are covered by Django tests;
 * here - the screen, so the API of the feed is stubbed and the stack asks no outside address.
 */
import type { Page, Request } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

const FEED_API = '**/api/v1/local/my-feed/';
const RUN_API = '**/api/v1/local/my-feed/run/';
const ADDRESS = 'https://files.e2e.test/cars.csv?key=1';
const FEED = {
  url: ADDRESS, submit_new: false, confirmed_at: '2026-12-25T10:00:00Z', paused: false, switched_off: false,
  running: false, next_run_at: '2026-12-26T10:00:00Z',
};
const DONE = {
  id: 1, trigger: 'manual', status: 'done', started_at: '2026-12-25T10:05:00Z', finished_at: '2026-12-25T10:05:10Z',
  error: '', total: 3, created: 2, updated: 0, hidden: 0, submitted: 0, waiting_photos: 0, problems: 1,
  row_errors: [{
    row: 4, title: '[E2E] Toyota Camry 1800', status: 'error',
    errors: [{ column: 'year', message: 'Рік має бути між 1900 та 2027.' }],
  }],
};
const REFUSED = {
  ...DONE, id: 2, status: 'refused', total: 0, created: 0, problems: 0, row_errors: [], error: 'Файл порожній.',
};
const isSave = (r: Request) => r.url().includes('/local/my-feed/') && r.method() === 'PUT';

/** Answers GET with the current state; the test changes `state` to what the server would say next. */
async function stubFeed(page: Page, state: { feed: object | null; runs: object[] }) {
  await page.route(FEED_API, async route => {
    if (route.request().method() === 'PUT') Object.assign(state, { feed: FEED, runs: [] });
    if (route.request().method() === 'DELETE') {
      Object.assign(state, { feed: null, runs: [] });
      return route.fulfill({ status: 204 });
    }
    return route.fulfill({ json: state });
  });
  return state;
}

test.describe('Dealer file by address', () => {
  test.beforeEach(async ({ request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled || !flags.dealer_feed_enabled, 'C2C або DEALER_FEED_ENABLED вимкнено на цьому стеку');
  });

  test.describe('dealer', () => {
    test.use({ storageState: storageStatePath('dealer') });

    test('adds a file, updates it now and sees the result @mobile', async ({ page }) => {
      const state = await stubFeed(page, { feed: null, runs: [] });
      await page.route(RUN_API, route => {
        const answer = { ...state };
        state.runs = [DONE];
        return route.fulfill({ status: 202, json: answer });
      });
      await page.goto('/me/local-listings/import');
      const block = page.getByRole('region', { name: 'Оновлювати з файлу за адресою' });
      await expect(block).toContainText('Фото додаєте на сайті');

      await block.getByLabel('Адреса файлу CSV').fill(ADDRESS);
      await expectNoRequest(page, isSave, async () => {
        await block.getByRole('button', { name: 'Додати файл' }).click();
      });
      await block.getByLabel('Це мій файл, маю право на публікацію').check();
      await block.getByLabel(/правилами розміщення/).check();
      await block.getByLabel(/не в розшуку/).check();
      const [saved] = await Promise.all([
        page.waitForRequest(isSave), block.getByRole('button', { name: 'Додати файл' }).click(),
      ]);
      expect(saved.postDataJSON()).toEqual({
        url: ADDRESS, submit_new: false, owns_file: true, agreed_to_rules: true, legal_confirmed: true,
      });
      await expect(block.getByRole('status')).toContainText('Збережено.');

      await block.getByRole('button', { name: 'Оновити зараз' }).click();
      const run = block.getByTestId('feed-run');
      await expect(run).toContainText('рядків 3, створено 2, змінено 0, приховано 0, із зауваженнями 1');
      await run.getByText('Зауваження до рядків').click();
      await expect(run.getByTestId('import-row')).toContainText('Рік має бути між 1900 та 2027.');
      await expect.poll(() => page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      )).toBeLessThanOrEqual(0);
    });

    test('an address without https is not sent', async ({ page }) => {
      await stubFeed(page, { feed: null, runs: [] });
      await page.goto('/me/local-listings/import');
      const block = page.getByRole('region', { name: 'Оновлювати з файлу за адресою' });
      await block.getByLabel('Адреса файлу CSV').fill('http://files.e2e.test/cars.csv');
      for (const label of ['Це мій файл, маю право на публікацію', /правилами розміщення/, /не в розшуку/]) {
        await block.getByLabel(label).check();
      }
      await expectNoRequest(page, isSave, async () => {
        await block.getByRole('button', { name: 'Додати файл' }).click();
      });
      expect(await block.getByLabel('Адреса файлу CSV').evaluate(
        (input: HTMLInputElement) => input.validity.patternMismatch)).toBe(true);
    });

    test('sees the pause and the reason, and can remove the file', async ({ page }) => {
      await stubFeed(page, { feed: { ...FEED, paused: true }, runs: [REFUSED] });
      await page.goto('/me/local-listings/import');
      const block = page.getByRole('region', { name: 'Оновлювати з файлу за адресою' });
      await expect(block.getByRole('alert')).toContainText('Оновлення призупинено');
      await expect(block.getByTestId('feed-run')).toContainText('Файл порожній.');
      await block.getByRole('button', { name: 'Прибрати файл' }).click();
      await page.getByRole('dialog').getByRole('button', { name: 'Прибрати' }).click();
      await expect(block.getByRole('status')).toContainText('Файл прибрано.');
      await expect(block.getByLabel('Адреса файлу CSV')).toHaveValue('');
    });

    test('a file disabled by the administrator cannot be updated or removed', async ({ page }) => {
      await stubFeed(page, { feed: { ...FEED, switched_off: true }, runs: [] });
      await page.goto('/me/local-listings/import');
      const block = page.getByRole('region', { name: 'Оновлювати з файлу за адресою' });
      await expect(block.getByRole('alert')).toContainText('вимкнув адміністратор');
      await expect(block.getByRole('button', { name: 'Оновити зараз' })).toBeDisabled();
      await expect(block.getByRole('button', { name: 'Прибрати файл' })).toBeDisabled();
    });
  });

  test.describe('not a dealer', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('has no block, and the server refuses', async ({ page }) => {
      await page.goto('/me/local-listings/import');
      await expect(page.getByText('Завантаження доступне перевіреним дилерам')).toBeVisible();
      await expect(page.getByLabel('Адреса файлу CSV')).toHaveCount(0);
      expect((await page.request.get('/api/v1/local/my-feed/')).status()).toBe(403);
    });
  });
});
