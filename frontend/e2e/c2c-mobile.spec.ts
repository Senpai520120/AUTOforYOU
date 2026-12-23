/**
 * E2E: ключові екрани C2C на телефоні (задача 4.8): без горизонтального скролу, головні кнопки у межах екрана і
 * натискаються. Проєкти mobile-chrome (Pixel 7) і mobile-safari (iPhone 13), ширини 375 і 390.
 * Нижню панель картки перевіряє mobile-action-bar.spec.ts, список і тред повідомлень та форму - mobile.spec.ts.
 */
import path from 'path';
import type { APIRequestContext, Locator, Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { openMobileFilters } from './helpers/listing-form';

type Flags = { c2c_enabled: boolean; c2c_public_posting_enabled: boolean };
let flags: Flags;

test.beforeAll(async ({ playwright, baseURL }) => {
  const ctx = await playwright.request.newContext({ baseURL });
  const res = await ctx.get('/api/v1/site-settings/');
  expect(res.status()).toBe(200);
  flags = await res.json();
  await ctx.dispose();
});

async function expectNoHorizontalScroll(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

/** Кнопка на екрані, не вилазить за його ширину і не накрита (trial: перевірка без натискання). */
async function expectUsable(page: Page, button: Locator) {
  await expect(button).toBeVisible();
  await button.click({ trial: true });
  const box = (await button.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(page.viewportSize()!.width);
}

async function seededListingId(seller: APIRequestContext): Promise<number> {
  const body = await (await seller.get('/api/v1/local/my-listings/')).json();
  const items: { id: number; description: string }[] = Array.isArray(body) ? body : body.results;
  const found = items.find((l) => l.description.startsWith('[E2E] Skoda Octavia (active)'));
  if (!found) throw new Error('e2e_seed: немає active-оголошення Skoda Octavia');
  return found.id;
}

for (const width of [375, 390]) {
  test.describe(`C2C на ${width} px @mobile`, () => {
    test.beforeEach(async ({ page }) => {
      test.skip(!flags.c2c_enabled || !flags.c2c_public_posting_enabled, 'Подача C2C закрита на цьому стеку');
      await page.setViewportSize({ width, height: 812 });
    });

    test.describe('покупець', () => {
      test.use({ storageState: storageStatePath('buyer') });

      test('/ua: розкриті фільтри вміщаються, «Застосувати» натискається', async ({ page }) => {
        await page.goto('/ua');
        await openMobileFilters(page);
        await expectNoHorizontalScroll(page);
        await expectUsable(page, page.getByRole('button', { name: 'Застосувати' }));
      });

      test('картка оголошення: «Подзвонити» і «Написати»', async ({ page, api }) => {
        await page.goto(`/local/${await seededListingId(await api('seller'))}`);
        const bar = page.getByRole('navigation', { name: 'Дії з оголошенням' });
        await expectUsable(page, bar.getByRole('button', { name: /Подзвонити/ }));
        await expectUsable(page, bar.getByRole('button', { name: 'Написати' }));
        await expectNoHorizontalScroll(page);
      });

      test('/me/messages: відкрита розмова, поле і «Надіслати»', async ({ page }) => {
        const conversations = await (await page.request.get('/api/v1/messages/conversations/')).json();
        await page.goto(`/me/messages?conv=${conversations.results[0].id}`);
        const field = page.getByRole('textbox', { name: 'Повідомлення' });
        await field.fill('[E2E] чернетка');
        await expectUsable(page, page.getByRole('button', { name: 'Надіслати' }));
        await expectNoHorizontalScroll(page);
      });
    });

    test.describe('продавець', () => {
      test.use({ storageState: storageStatePath('seller') });

      test('/local/new: керування двома фото без hover, кнопка подачі', async ({ page }) => {
        await page.goto('/local/new');
        await expect(page.getByRole('heading', { name: 'Подати оголошення' })).toBeVisible();
        const photos = path.join(__dirname, 'fixtures');
        await page.locator('input[type=file]').setInputFiles([path.join(photos, 'car-1.jpg'), path.join(photos, 'car-2.jpg')]);
        const remove = page.getByRole('button', { name: 'Видалити фото' });
        await expect(remove).toHaveCount(2);
        for (const button of await remove.all()) {
          await expect(button).toHaveCSS('opacity', '1');
          await expectUsable(page, button);
        }
        await page.getByRole('checkbox', { name: /правилами/ }).check();
        await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
        await expectUsable(page, page.getByRole('button', { name: 'Надіслати на модерацію' }));
        await expectNoHorizontalScroll(page);
      });

      test('/me/local-listings: картки з кнопками вміщаються', async ({ page }) => {
        await page.goto('/me/local-listings');
        await expectUsable(page, page.getByRole('button', { name: /Позначити проданим/ }).first());
        await expectNoHorizontalScroll(page);
      });
    });
  });
}
