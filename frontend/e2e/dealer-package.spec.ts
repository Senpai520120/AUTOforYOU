/**
 * E2E (9.19): the dealer's cabinet shows the limit and the package on sale. Limits, grants and notices are covered by
 * Django tests; here - the screen. The e2e dealer has no verified phone, so the bulk submission answer is stubbed.
 */
import { test, expect, storageStatePath } from './fixtures';

test.describe('Ліміт оголошень і пакет дилера', () => {
  test.beforeEach(async ({ request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
  });

  test.describe('дилер', () => {
    test.use({ storageState: storageStatePath('dealer') });

    test('бачить ліміт, пакет і куди залишити заявку @mobile', async ({ page }) => {
      await page.goto('/me/local-listings');
      const limit = page.getByRole('region', { name: 'Ліміт оголошень' });
      await expect(limit).toContainText(/Активних: \d+ з \d+/);
      await expect(limit).toContainText('Пакет дилера');
      await expect(limit.getByRole('link', { name: 'Залишити заявку' })).toHaveAttribute('href', '/contacts');
      await expect.poll(() => page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      )).toBeLessThanOrEqual(0);
    });

    test('партнер бачить «Без обмежень» без пропозиції пакета', async ({ page }) => {
      await page.route('**/api/v1/local/my-dealer-limit/', route => route.fulfill({
        json: { active: 12, limit: null, is_partner: true, package: null, plans: [] },
      }));
      await page.goto('/me/local-listings');
      const limit = page.getByRole('region', { name: 'Ліміт оголошень' });
      await expect(limit).toContainText('Активних: 12. Без обмежень');
      await expect(limit.getByTestId('partner-badge')).toHaveText('Партнер AUTOforYOU');
      await expect(limit.getByRole('link', { name: 'Залишити заявку' })).toHaveCount(0);
    });

    test('надсилає всі готові чернетки й показує відмови', async ({ page }) => {
      await page.route('**/api/v1/local/drafts/submit/', route => route.fulfill({
        json: {
          rows: [
            { listing_id: 1, title: '[E2E] Toyota Camry 2019', status: 'ok', message: '' },
            { listing_id: 2, title: '[E2E] Toyota Camry 2018', status: 'error', message: 'Досягнуто ліміт.' },
          ],
          next_after: 2, remaining: 0,
        },
      }));
      await page.goto('/me/local-listings?tab=draft');
      await page.getByRole('button', { name: 'Надіслати всі готові на перевірку' }).click();
      await expect(page.getByRole('status').filter({ hasText: 'Надіслано: 1. Не надіслано: 1.' }))
        .toContainText('Toyota Camry 2018: Досягнуто ліміт.');
    });
  });

  test.describe('не дилер', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('не бачить ліміту дилера', async ({ page }) => {
      await page.goto('/me/local-listings');
      await expect(page.getByRole('heading', { level: 1, name: 'Мої оголошення' })).toBeVisible();
      await expect(page.getByRole('region', { name: 'Ліміт оголошень' })).toHaveCount(0);
    });
  });
});
