/**
 * E2E: profile photo.
 *
 * - The photo is then seen on `/me`, in the side panel and in the header of a phone.
 * - Success: a chosen picture is cut in the dialog, uploaded only by «Зберегти», appears on the profile and in
 *   the header, and can be removed.
 * - Bypass: a file that is not a picture sends nothing; «Скасувати» sends nothing.
 */
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

const AVATAR_PATH = '/api/v1/auth/profile/avatar/';

/** A picture large enough for a photo; the seed fixtures are thumbnails. */
async function picture(page: Page) {
  const base64 = await page.evaluate(() => {
    const canvas = document.createElement('canvas');
    canvas.width = 900;
    canvas.height = 600;
    const context = canvas.getContext('2d')!;
    context.fillStyle = '#0f766e';
    context.fillRect(0, 0, 900, 600);
    context.fillStyle = '#fbbf24';
    context.fillRect(300, 150, 300, 300);
    return canvas.toDataURL('image/jpeg').split(',')[1];
  });
  return { name: 'me.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(base64, 'base64') };
}

const sentTo = (method: string) => (r: { url(): string; method(): string }) =>
  r.url().endsWith(AVATAR_PATH) && r.method() === method;

test.describe('Profile photo', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test.afterEach(async ({ api }) => {
    const buyer = await api('buyer');
    await buyer.delete(AVATAR_PATH);
  });

  test('add, crop, save and remove', async ({ page, header }) => {
    await page.goto('/me/profile');
    const section = page.getByRole('region', { name: 'Фото профілю' });
    await expect(section.getByRole('button', { name: 'Додати фото' })).toBeVisible();

    const dialog = page.getByRole('dialog', { name: 'Фото профілю' });
    const file = await picture(page);
    await expectNoRequest(page, sentTo('POST'), async () => {
      await section.getByTestId('avatar-input').setInputFiles(file);
      await dialog.getByRole('application', { name: 'Область обрізання фото' }).press('+');
      await dialog.getByRole('button', { name: 'Скасувати' }).click();
    });
    await expect(dialog).toBeHidden();

    await section.getByTestId('avatar-input').setInputFiles(file);
    await dialog.getByLabel('Масштаб').fill('2');
    const uploaded = page.waitForResponse((r) => sentTo('POST')(r.request()));
    await dialog.getByRole('button', { name: 'Зберегти' }).click();
    expect((await uploaded).status()).toBe(200);
    await expect(section.getByRole('status')).toHaveText('Фото збережено.');
    await expect(section.getByRole('img', { name: 'Ваше фото профілю' })).toBeVisible();
    await expect(header.accountButton.getByTestId('avatar').locator('img')).toHaveAttribute('src', /\/media\/avatars\/thumbs\//);
    // Saving the photo alone stays here.
    await expect(page).toHaveURL(/\/me\/profile$/);

    const thumb = /\/media\/avatars\/thumbs\//;
    await page.goto('/me');
    const greeting = page.getByRole('main').getByRole('link', { name: 'Фото профілю' });
    await expect(greeting).toHaveAttribute('href', '/me/profile');
    await expect(greeting.locator('img')).toHaveAttribute('src', thumb);
    await expect(page.getByTestId('side-nav').getByTestId('avatar').locator('img')).toHaveAttribute('src', thumb);

    const desktop = page.viewportSize()!;
    await page.setViewportSize({ width: 360, height: 812 });
    await expect(page.getByRole('banner').getByRole('link', { name: 'Мій кабінет' }).locator('img')).toHaveAttribute('src', thumb);
    await page.setViewportSize(desktop);
    await greeting.click();
    await expect(page).toHaveURL(/\/me\/profile$/);

    await section.getByRole('button', { name: 'Видалити' }).click();
    await page.getByRole('dialog', { name: 'Видалити фото?' }).getByRole('button', { name: 'Видалити' }).click();
    await expect(section.getByRole('status')).toHaveText('Фото видалено.');
    await expect(header.accountButton.getByTestId('avatar').locator('img')).toHaveCount(0);
  });

  test('a file that is not a picture is refused before anything is sent', async ({ page }) => {
    await page.goto('/me/profile');
    const section = page.getByRole('region', { name: 'Фото профілю' });
    await expectNoRequest(page, sentTo('POST'), async () => {
      await section.getByTestId('avatar-input').setInputFiles(
        { name: 'me.gif', mimeType: 'image/gif', buffer: Buffer.from('GIF89a') });
    });
    await expect(section.getByRole('alert')).toHaveText('Оберіть зображення JPEG, PNG або WebP.');
    await expect(page.getByRole('dialog')).toHaveCount(0);
  });
});
