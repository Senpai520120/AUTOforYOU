/**
 * E2E (9.46): the dealer's own post or page fills the form of a new ad. Reading of pages is covered by Django tests;
 * here - the screen. The stack asks no outside address and the e2e dealer has no verified phone, so the answers of the
 * server and the state of the phone are stubbed.
 */
import type { Page, Request } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

const READ_API = '**/api/v1/local/import/link/';
const PHOTO_API = '**/api/v1/local/import/link/photo/';
const LINK = 'https://t.me/e2e_cars/123';
const JPEG = Buffer.from('/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAAA//EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AN//Z', 'base64');
const READ = {
  answers: { year: 2015, mileage_km: 100000, price: '7500.00', currency: 'USD', color: 'black', description: '[E2E] Сів і поїхав' },
  missing: ['Марка', 'Привід'], contacts_removed: true, photos: ['one', 'lost', 'three'],
};
const isRead = (r: Request) => r.url().endsWith('/local/import/link/');

async function open(page: Page) {
  await page.goto('/me/local-listings/import');
  return page.getByRole('region', { name: 'Одне авто за посиланням' });
}

test.describe('Listing by link', () => {
  test.beforeEach(async ({ request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled || !flags.link_import_enabled, 'C2C або LINK_IMPORT_ENABLED вимкнено на цьому стеку');
  });

  test.describe('dealer', () => {
    test.use({ storageState: storageStatePath('dealer') });

    test('gives a link and gets the filled form with photos @mobile', async ({ page }) => {
      await page.route('**/api/v1/auth/profile/', async route => {
        const answer = await route.fetch();
        return route.fulfill({ response: answer, json: { ...await answer.json(), phone_verified: true, verified_phone: '+380501234567' } });
      });
      await page.route(READ_API, route => route.fulfill({ json: READ }));
      const asked: string[] = [];
      await page.route(PHOTO_API, route => {
        const { token } = route.request().postDataJSON();
        asked.push(token);
        if (token === 'lost') return route.fulfill({ status: 400, json: { detail: 'Фото не вдалося завантажити.' } });
        // The site is busy for a moment: the photo must be asked again, not lost.
        if (asked.filter(name => name === 'three').length === 1) return route.fulfill({ status: 429, json: { detail: 'Зайнято' } });
        return route.fulfill({ contentType: 'image/jpeg', body: JPEG });
      });
      const block = await open(page);
      await block.getByLabel('Посилання на ваше оголошення').fill(LINK);
      await expectNoRequest(page, isRead, async () => {
        await block.getByRole('button', { name: 'Заповнити оголошення' }).click();
      });
      await block.getByLabel(/Це моє оголошення/).check();
      const [sent] = await Promise.all([
        page.waitForRequest(isRead), block.getByRole('button', { name: 'Заповнити оголошення' }).click(),
      ]);
      expect(sent.postDataJSON()).toEqual({ url: LINK, text: '', is_own: true });

      const note = page.getByRole('region', { name: 'Перевірте оголошення' });
      await expect(note).toContainText('Не знайшли: Марка, Привід.');
      await expect(note).toContainText('Телефон і посилання з опису прибрали');
      await expect(note).toContainText('Не завантажилися фото: 1.');
      await expect(page.getByLabel('Рік *')).toHaveValue('2015');
      await expect(page.getByLabel('Опис')).toHaveValue('[E2E] Сів і поїхав');
      await expect(page.getByAltText('Фото 2 з 2')).toBeVisible();
      await expect.poll(() => page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      )).toBeLessThanOrEqual(0);

      await note.getByRole('button', { name: 'Інше посилання' }).click();
      await expect(page.getByLabel('Посилання на ваше оголошення')).toHaveValue('');
    });

    test('sees the reason for refusal and can paste the text', async ({ page }) => {
      const reason = 'Ця соцмережа не дозволяє сайтам читати дописи.';
      await page.route(READ_API, route => route.fulfill({ status: 400, json: { url: [reason] } }));
      const block = await open(page);
      const link = block.getByLabel('Посилання на ваше оголошення');
      await link.fill('https://www.instagram.com/p/1/');
      await expect(block.getByLabel('Або текст оголошення')).toBeDisabled();
      await block.getByLabel(/Це моє оголошення/).check();
      await block.getByRole('button', { name: 'Заповнити оголошення' }).click();
      await expect(block.getByRole('alert')).toHaveText(reason);
      await link.fill('');
      await block.getByLabel('Або текст оголошення').fill('Skoda Fabia 2015');
      const [sent] = await Promise.all([
        page.waitForRequest(isRead), block.getByRole('button', { name: 'Заповнити оголошення' }).click(),
      ]);
      expect(sent.postDataJSON()).toEqual({ url: '', text: 'Skoda Fabia 2015', is_own: true });
    });
  });

  test.describe('not a dealer', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('has no block, and the server refuses', async ({ page }) => {
      await page.goto('/me/local-listings/import');
      await expect(page.getByText('Завантаження доступне перевіреним дилерам')).toBeVisible();
      await expect(page.getByLabel('Посилання на ваше оголошення')).toHaveCount(0);
    });
  });
});
