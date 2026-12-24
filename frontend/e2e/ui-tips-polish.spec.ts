/**
 * E2E: task 10.36 - password rules up front, reset of an empty broker list, the visible name of the menu button.
 */
import { test, expect, storageStatePath } from './fixtures';

test.describe('10.36 cabinet', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('password rules are shown before typing on the security page', async ({ page }) => {
    await page.goto('/me/security');
    await expect(page.getByTestId('password-rules').locator('[data-ok="false"]')).toHaveCount(3);
    await expect(page.getByLabel('Новий пароль', { exact: true })).toHaveAccessibleDescription(/Щонайменше 8 символів/);
  });
});

test.describe('10.36 broker on a phone', () => {
  test.use({ storageState: storageStatePath('broker'), viewport: { width: 390, height: 844 } });

  test('@mobile an empty filtered list resets the filters, no horizontal scroll', async ({ page }) => {
    await page.goto('/broker/leads?utm_source=e2e-no-such-source');
    await page.getByRole('button', { name: 'Скинути фільтри' }).click();
    await expect(page).toHaveURL(/\/broker\/leads$/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });
});

test.describe('10.36 header on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test('@mobile the menu button has a visible name', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('button', { name: 'Меню' })).toHaveText('Меню');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });
});
