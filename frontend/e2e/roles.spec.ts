import { test, expect, storageStatePath } from './fixtures';

const API = process.env.E2E_API_URL ?? 'http://localhost';
const consentInit = () => window.localStorage.setItem('cookie_consent', 'necessary');

// 13.14: плитки кабінету за флагом і роллю. UI лише ховає, доступ вирішує сервер (404 модуля / «Доступ обмежено»).
test.describe('Кабінет: плитки за флагами і ролями (13.14)', () => {
  test.describe('верифікований дилер', () => {
    test.use({ storageState: storageStatePath('dealer') });
    test.beforeEach(async ({ page }) => { await page.addInitScript(consentInit); });

    test('B2B вимкнено: плитки /b2b немає і прямий захід /b2b → 404', async ({ page, request }) => {
      const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
      await page.goto('/me');
      await expect(page.getByText('✓ Верифіковано')).toBeVisible();
      expect(cfg.b2b_enabled, 'e2e-стек тримає B2B вимкненим (.env.e2e)').toBe(false);
      await expect(page.locator('a[href="/b2b"]')).toHaveCount(0);
      const resp = await page.goto('/b2b');
      expect(resp?.status()).toBe(404);
    });

    test.fixme('13.14-B2B → позитив (плитка /b2b видна верифікованому дилеру) потребує окремого стека з B2B_ENABLED=true; e2e-стек тримає B2B вимкненим', async ({ page }) => {
      await page.goto('/me');
      await expect(page.locator('a[href="/b2b"]')).toHaveCount(1);
    });

    test('«Стати дилером» верифікованому дилеру не показується', async ({ page }) => {
      await page.goto('/me');
      await expect(page.getByText('✓ Верифіковано')).toBeVisible();
      await expect(page.locator('a[href="/dealers/apply"]')).toHaveCount(0);
    });
  });

  test.describe('покупець', () => {
    test.use({ storageState: storageStatePath('buyer') });
    test.beforeEach(async ({ page }) => { await page.addInitScript(consentInit); });

    test('B2B вимкнено: немає плитки /b2b, прямий захід → 404', async ({ page, request }) => {
      const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
      expect(cfg.b2b_enabled, 'e2e-стек тримає B2B вимкненим (.env.e2e)').toBe(false);
      await page.goto('/me');
      await expect(page.getByRole('link', { name: /Мої розрахунки/ })).toBeVisible();
      await expect(page.locator('a[href="/b2b"]')).toHaveCount(0);
      const resp = await page.goto('/b2b');
      expect(resp?.status()).toBe(404);
    });

    test('shipments і dealers вимкнено: плиток /me/shipments і /dealers/apply немає, прямі заходи — сторінка 404', async ({ page, request }) => {
      const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
      expect(cfg.shipments_enabled, 'e2e-стек тримає SHIPMENTS вимкненим (.env.e2e)').toBe(false);
      expect(cfg.dealers_enabled, 'e2e-стек тримає DEALERS вимкненим (.env.e2e)').toBe(false);
      await page.goto('/me');
      await expect(page.getByRole('link', { name: /Мої розрахунки/ })).toBeVisible();
      await expect(page.locator('a[href="/me/shipments"]')).toHaveCount(0);
      await expect(page.locator('a[href="/dealers/apply"]')).toHaveCount(0);
      // /me/shipments: app/me/loading.tsx уже запустив стрим, тому HTTP 200, але сторінка 404 (як у module-flags.spec).
      await page.goto('/me/shipments');
      await expect(page.getByRole('heading', { name: 'Сторінку не знайдено' })).toBeVisible();
      const apply = await page.goto('/dealers/apply');
      expect(apply?.status()).toBe(404);
    });

    test('плитка /me/favorites є, лише якщо увімкнено лоти або повний C2C (c2c_enabled і c2c_public_posting_enabled)', async ({ page, request }) => {
      const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
      await page.goto('/me');
      await expect(page.getByRole('link', { name: /Мої розрахунки/ })).toBeVisible();
      const expected = cfg.lots_enabled === true || (cfg.c2c_enabled === true && cfg.c2c_public_posting_enabled === true) ? 1 : 0;
      await expect(page.locator('a[href="/me/favorites"]')).toHaveCount(expected);
    });
  });
});

test.describe('Ролі і права (1.2)', () => {
  test.describe('верифікований дилер', () => {
    test.use({ storageState: storageStatePath('dealer') });
    test.fixme('2.8 → модуль заморожено до 2.9/2.10/2.11/3.3: бачить дошку B2B, а не «Доступ обмежено»', async ({ page }) => {
      await page.goto('/b2b');
      await expect(page.getByRole('heading', { name: 'Доступ обмежено' })).toHaveCount(0);
      await expect(page).toHaveURL(/\/b2b/);
    });
  });

  test.describe('самозваний admin', () => {
    test.use({ storageState: storageStatePath('fakeadmin') });
    test.fixme('2.8 → модуль заморожено до 2.9/2.10/2.11/3.3: роль admin без is_staff і верифікації: на /b2b «Доступ обмежено» (09-S2)', async ({ page }) => {
      await page.goto('/b2b');
      await expect(page.getByRole('heading', { name: 'Доступ обмежено' })).toBeVisible();
    });
  });

  test.describe('брокер', () => {
    test.use({ storageState: storageStatePath('broker') });
    test('у /me мітка «Брокер»', async ({ page }) => {
      await page.goto('/me');
      await expect(page.getByText('Брокер', { exact: true })).toBeVisible();
    });
    test.fixme('2.8 → модуль заморожено до 2.9/2.10/2.11/3.3: is_staff не дає B2B: у шапці немає посилання «B2B», на /b2b «Доступ обмежено» (1.2b)', async ({ page }) => {
      await page.goto('/b2b');
      await expect(page.getByRole('heading', { name: 'Доступ обмежено' })).toBeVisible();
      await expect(page.getByRole('link', { name: 'B2B', exact: true })).toHaveCount(0);
    });
  });

  test('на формі реєстрації немає вибору ролі', async ({ page }) => {
    await page.goto('/register');
    await expect(page.getByLabel(/Погоджуюсь з/)).toBeVisible();
    await expect(page.locator('select')).toHaveCount(0);
    await expect(page.getByText('Перекупник')).toHaveCount(0);
  });
});
