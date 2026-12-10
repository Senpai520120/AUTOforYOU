import { test, expect, storageStatePath } from './fixtures';

const API = process.env.E2E_API_URL ?? 'http://localhost';
const consentInit = () => window.localStorage.setItem('cookie_consent', 'necessary');

// 13.14: плитки кабінету за флагом і роллю. UI лише ховає, доступ вирішує сервер (404 модуля / «Доступ обмежено»).
test.describe('Кабінет: плитки за флагами і ролями (13.14)', () => {
  test.describe('верифікований дилер', () => {
    test.use({ storageState: storageStatePath('dealer') });
    test.beforeEach(async ({ page }) => { await page.addInitScript(consentInit); });

    test('плитка /b2b є лише при b2b_enabled; без флага плитки немає і прямий захід /b2b → 404', async ({ page, request }) => {
      const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
      await page.goto('/me');
      await expect(page.getByText('✓ Верифіковано')).toBeVisible();
      if (cfg.b2b_enabled === true) {
        await expect(page.locator('a[href="/b2b"]')).toHaveCount(1);
      } else {
        await expect(page.locator('a[href="/b2b"]')).toHaveCount(0);
        const resp = await page.goto('/b2b');
        expect(resp?.status()).toBe(404);
      }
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

    test('немає плитки /b2b; прямий захід: 404 (модуль вимкнено) або «Доступ обмежено» (модуль увімкнено)', async ({ page, request }) => {
      const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
      await page.goto('/me');
      await expect(page.getByRole('link', { name: /Мої розрахунки/ })).toBeVisible();
      await expect(page.locator('a[href="/b2b"]')).toHaveCount(0);
      const resp = await page.goto('/b2b');
      if (cfg.b2b_enabled === true) {
        await expect(page.getByRole('heading', { name: 'Доступ обмежено' })).toBeVisible();
      } else {
        expect(resp?.status()).toBe(404);
      }
    });

    test('плитка /me/shipments і /dealers/apply збігаються з прапорцями shipments_enabled / dealers_enabled', async ({ page, request }) => {
      const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
      await page.goto('/me');
      await expect(page.getByRole('link', { name: /Мої розрахунки/ })).toBeVisible();
      await expect(page.locator('a[href="/me/shipments"]')).toHaveCount(cfg.shipments_enabled === true ? 1 : 0);
      await expect(page.locator('a[href="/dealers/apply"]')).toHaveCount(cfg.dealers_enabled === true ? 1 : 0);
    });

    test('плитка /me/favorites є, лише якщо увімкнено лоти або C2C', async ({ page, request }) => {
      const cfg = await (await request.get(`${API}/api/v1/site-settings/`)).json();
      await page.goto('/me');
      await expect(page.getByRole('link', { name: /Мої розрахунки/ })).toBeVisible();
      const expected = cfg.lots_enabled === true || cfg.c2c_enabled === true ? 1 : 0;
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
