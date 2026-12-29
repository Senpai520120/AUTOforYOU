import { test, expect, storageStatePath } from './fixtures';

// Lot import in Django Admin (task 3.3). The e2e stack is started with LOTS_ENABLED=false.
test.describe('Lot import (3.3)', () => {
  test.describe('regular user', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('bypass: the import form leads to the admin login', async ({ page }) => {
      await page.goto('/admin/integrations/import-lot/');
      await expect(page).toHaveURL(/\/admin\/login\//);
      await expect(page.getByLabel('VIN')).toHaveCount(0);
    });
  });

  test('while the module is off, the import API and the catalog respond with 404', async ({ request }) => {
    const { lots_enabled: lotsEnabled } = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(lotsEnabled, 'стек з LOTS_ENABLED=true');
    expect((await request.post('/api/v1/lots/import/', { data: {} })).status()).toBe(404);
    expect((await request.get('/api/v1/listings/')).status()).toBe(404);
  });

  // Needs an admin superuser with the admin role (e2e_seed does not create one) and a stack with
  // LOTS_ENABLED=true.
  // The manual form, field errors and marks in favorites are covered by Django tests.
  test.fixme('3.3 → e2e_seed + LOTS_ENABLED: the lot from the «Імпорт лоту» form is visible in /listings', async () => {});
});
