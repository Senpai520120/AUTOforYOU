/**
 * E2E: account types at registration (guided choice, regions for importers, editing in the profile).
 * Module flags are set by patching the public settings, so the run does not depend on the stack's .env.
 */
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { e2ePassword } from './helpers/password';
import { LoginPage } from './pages/LoginPage';

test.use({ storageState: { cookies: [], origins: [] } });

async function setModules(page: Page, flags: { services_enabled: boolean; dealers_enabled: boolean }) {
  await page.route('**/api/v1/site-settings/', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), ...flags } });
  });
}

async function fillAccount(page: Page, email: string, password: string) {
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').first().fill(password);
  await page.locator('input[type="password"]').nth(1).fill(password);
  await page.getByLabel(/Погоджуюсь з/).check();
  await page.getByLabel(/18 років/).check();
}

const isRegisterPost = (r: { url(): string; method(): string }) =>
  r.url().includes('/auth/register/') && r.method() === 'POST';

test('importer registers with regions, sees the next step and finds the types in the profile', async ({ page, uniqueEmail }) => {
  await setModules(page, { services_enabled: false, dealers_enabled: true });
  const password = e2ePassword();
  await page.goto('/register');

  const privatePerson = page.getByRole('checkbox', { name: 'Купити або продати авто' });
  await expect(privatePerson).toBeChecked();
  await expect(page.getByRole('checkbox', { name: 'США' })).toHaveCount(0);
  // Keyboard only: the card's checkbox is reachable and toggles with Space.
  const importer = page.getByRole('checkbox', { name: 'Приганяю авто з-за кордону' });
  await importer.focus();
  await page.keyboard.press('Space');
  await expect(importer).toBeChecked();
  await page.getByRole('checkbox', { name: 'США' }).check();
  await page.getByRole('checkbox', { name: 'Азія' }).check();
  await fillAccount(page, uniqueEmail, password);

  const [request] = await Promise.all([
    page.waitForRequest(isRegisterPost),
    page.getByRole('button', { name: 'Зареєструватися' }).click(),
  ]);
  expect(request.postDataJSON()).toMatchObject({
    account_types: ['private', 'importer'], import_regions: ['usa', 'asia'],
  });
  await expect(page.getByRole('heading', { name: 'Перевірте пошту' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Подати заявку дилера' }))
    .toHaveAttribute('href', '/login?next=%2Fdealers%2Fapply');

  const loginPage = new LoginPage(page);
  await loginPage.goto('/me/profile');
  await loginPage.login(uniqueEmail, password);
  await expect(page).toHaveURL(/\/me\/profile$/);
  await expect(importer).toBeChecked();
  await expect(page.getByRole('checkbox', { name: 'Азія' })).toBeChecked();
  await expect(page.getByRole('checkbox', { name: 'Європа' })).not.toBeChecked();

  await importer.uncheck();
  await page.getByRole('button', { name: 'Зберегти' }).click();
  await expect(page).toHaveURL(/\/me$/);
  await expect(page.getByTestId('flash-message')).toHaveText('Зміни збережено');
  await page.goto('/me/profile');
  await expect(privatePerson).toBeChecked();
  await expect(importer).not.toBeChecked();
});

test('importer without a region is stopped before any request', async ({ page, uniqueEmail }) => {
  await page.goto('/register');
  await page.getByRole('checkbox', { name: 'Приганяю авто з-за кордону' }).check();
  await fillAccount(page, uniqueEmail, e2ePassword());
  await expectNoRequest(page, isRegisterPost, () => page.getByRole('button', { name: 'Зареєструватися' }).click());
  await expect(page.getByText('Оберіть хоча б один регіон.')).toBeVisible();
});

test('the master card follows the services module', async ({ page }) => {
  await setModules(page, { services_enabled: false, dealers_enabled: false });
  // Before the answer there is no master card either, so its absence would prove nothing.
  const settings = page.waitForResponse('**/api/v1/site-settings/');
  await page.goto('/register');
  await settings;
  await expect(page.getByRole('checkbox', { name: 'Продаю авто як бізнес' })).toBeVisible();
  await expect(page.getByRole('checkbox', { name: 'Надаю послуги (майстер)' })).toHaveCount(0);

  // The later route wins.
  await setModules(page, { services_enabled: true, dealers_enabled: false });
  await page.reload();
  await expect(page.getByRole('checkbox', { name: 'Надаю послуги (майстер)' })).toBeVisible();
});
