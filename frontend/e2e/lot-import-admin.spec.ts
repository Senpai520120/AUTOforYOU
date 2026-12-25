import { test, expect, storageStatePath } from './fixtures';

// Імпорт лоту в Django Admin (задача 3.3). Стек e2e піднято з LOTS_ENABLED=false.
test.describe('Імпорт лотів (3.3)', () => {
  test.describe('звичайний користувач', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('обхід: форма імпорту веде на вхід в адмінку', async ({ page }) => {
      await page.goto('/admin/integrations/import-lot/');
      await expect(page).toHaveURL(/\/admin\/login\//);
      await expect(page.getByLabel('VIN')).toHaveCount(0);
    });
  });

  test('поки модуль вимкнено, API імпорту та каталог відповідають 404', async ({ request }) => {
    const { lots_enabled: lotsEnabled } = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(lotsEnabled, 'стек з LOTS_ENABLED=true');
    expect((await request.post('/api/v1/lots/import/', { data: {} })).status()).toBe(404);
    expect((await request.get('/api/v1/listings/')).status()).toBe(404);
  });

  // Потрібні суперкористувач адмінки з роллю admin (e2e_seed його не створює) і стек з LOTS_ENABLED=true.
  // Ручну форму, помилки полів і пометки в обраному покривають Django-тести.
  test.fixme('3.3 → e2e_seed + LOTS_ENABLED: лот з форми «Імпорт лоту» видно в /listings', async () => {});
});
