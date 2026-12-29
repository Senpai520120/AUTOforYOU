/**
 * E2E: audit log and user blocking (task 1.13).
 * Data - e2e_seed. e2e_seed does not yet create an administrator (role=admin/superuser) or a blocked user,
 * so scenarios with them are test.fixme until accounts are added to e2e_seed.
 * A non-admin employee - broker@e2e.test (is_staff, role broker).
 */
import { test, expect } from './fixtures';

const PASSWORD = process.env.E2E_PASSWORD ?? '';
const AUDIT_URL = '/admin/audit/auditlog/';

async function adminLogin(page: import('@playwright/test').Page, email: string) {
  await page.goto('/admin/login/?next=/admin/');
  await page.getByLabel(/email|користувач|username/i).fill(email);
  await page.getByLabel(/пароль|password/i).fill(PASSWORD);
  await page.getByRole('button', { name: /увійти|log in/i }).click();
  await expect(page).toHaveURL(/\/admin\/$/);
}

test.describe('Audit log (1.13)', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('bypass: a staff member without the admin role gets 403 on the log', async ({ page }) => {
    await adminLogin(page, 'broker@e2e.test');
    const resp = await page.goto(AUDIT_URL);
    expect(resp?.status()).toBe(403);
    await page.goto('/admin/');
    await expect(page.getByRole('link', { name: 'Журнал аудиту' })).toHaveCount(0);
  });

  test('bypass: a guest on the log - goes to the admin login', async ({ page }) => {
    await page.goto(AUDIT_URL);
    await expect(page).toHaveURL(/\/admin\/login\//);
  });

  test.fixme('1.13 → e2e_seed: admin blocks with a reason, log keeps the author; blocked user sees text without reason', async ({ page }) => {
    await adminLogin(page, 'admin@e2e.test');
    await page.goto('/admin/users/customuser/?q=seller%40e2e.test');
    await page.locator('input[name="_selected_action"]').first().check();
    await page.locator('select[name="action"]').selectOption('ban_users');
    await page.getByRole('button', { name: /виконати|go/i }).click();
    await page.getByLabel('Вкажіть причину блокування').fill('[E2E] Спам');
    await page.getByRole('button', { name: 'Підтвердити' }).click();
    await page.goto(AUDIT_URL);
    await expect(page.getByRole('row').filter({ hasText: '[E2E] Спам' })).toHaveCount(1);
  });

  test.fixme('1.13 → e2e_seed: blocking without a reason shows an error and blocks nobody', async ({ page }) => {
    await adminLogin(page, 'admin@e2e.test');
    await page.goto('/admin/users/customuser/?q=seller%40e2e.test');
    await page.locator('input[name="_selected_action"]').first().check();
    await page.locator('select[name="action"]').selectOption('ban_users');
    await page.getByRole('button', { name: /виконати|go/i }).click();
    await page.getByRole('button', { name: 'Підтвердити' }).click();
    await expect(page.getByRole('alert')).toHaveText("Причину блокування вказати обов'язково");
  });

  test.fixme('1.13 → e2e_seed: blocked on /login sees «Акаунт заблоковано. Зверніться до підтримки», old access → 401', async ({ page }) => {
    await page.goto('/login');
    await page.getByLabel('Email').fill('blocked@e2e.test');
    await page.getByLabel('Пароль').fill(PASSWORD);
    await page.getByRole('button', { name: 'Увійти' }).click();
    await expect(page.getByRole('alert')).toHaveText('Акаунт заблоковано. Зверніться до підтримки');
  });
});
