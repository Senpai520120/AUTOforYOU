import { test, expect, storageStatePath } from './fixtures';

// Integration status page in the Django Admin (task 3.1, 23-P27).
test.describe('Integration status in the admin (3.1)', () => {
  // Requires an admin superuser with the integrations.view_integrationhealth permission, which e2e_seed does
  // not create
  // (staff@e2e.test — only is_staff without permissions). Remove the fixme after adding such a user to
  // e2e_seed.
  test.fixme('3.1 → e2e_seed: a superuser sees a table of ≥ 8 rows, Opendatabot «Не налаштовано», the key value is absent', async ({ page }) => {
    await page.goto('/admin/login/?next=/admin/');
    await page.getByLabel(/email|користувач|username/i).fill(`admin@e2e.test`);
    await page.getByLabel(/пароль|password/i).fill(process.env.E2E_PASSWORD ?? '');
    await page.getByRole('button', { name: /увійти|log in/i }).click();
    await page.getByRole('link', { name: 'Статус інтеграцій' }).click();
    await expect(page.locator('#integrations-status-table tbody tr')).toHaveCount(8);
    const row = page.locator('tr[data-provider="opendatabot"]');
    await expect(row).toContainText('Не налаштовано');
    await expect(row).toContainText('OPENDATABOT_API_KEY');
  });

  test.describe('regular user', () => {
    test.use({ storageState: storageStatePath('buyer') });
    test('bypass: /admin/integrations/status/ leads to the admin login, no table', async ({ page }) => {
      await page.goto('/admin/integrations/status/');
      await expect(page).toHaveURL(/\/admin\/login\//);
      await expect(page.locator('#integrations-status-table')).toHaveCount(0);
    });
  });
});
