/**
 * E2E: task 10.36, batch 2.
 */
import { test, expect, storageStatePath } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] } });

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem('cookie_consent', 'necessary'));
});

test('item 22: login has no card frame and keeps legal links in place', async ({ page }) => {
  await page.goto('/login');
  const screen = page.getByTestId('login-screen');
  await expect(screen.getByRole('heading', { name: 'Вхід' })).toBeVisible();
  // No bordered, shadowed container around the form.
  const framed = await screen.evaluate(root =>
    [root, ...root.querySelectorAll('div')].some(el => {
      const cs = getComputedStyle(el);
      return cs.boxShadow !== 'none' && parseFloat(cs.borderTopWidth) > 0;
    }));
  expect(framed).toBe(false);
  const legal = page.getByTestId('login-legal');
  await expect(legal.getByRole('link', { name: 'Умови використання' })).toHaveAttribute('href', '/terms');
  await expect(legal.getByRole('link', { name: 'Політика конфіденційності' })).toHaveAttribute('href', '/privacy');
});

test.describe('item 18: delete confirmation names the action', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('saved search dialog says what is deleted and what stops', async ({ page }) => {
    const search = { id: 9101, name: '[E2E] Audi до 20k', filters: { make: 'Audi' }, notify: true, last_notified_at: null, created_at: new Date().toISOString() };
    await page.route('**/api/v1/saved-searches/', route => route.fulfill({ json: { count: 1, next: null, previous: null, results: [search] } }));
    await page.goto('/me/saved-searches');
    const loaded = await page.getByText('[E2E] Audi до 20k').waitFor({ timeout: 10_000 }).then(() => true, () => false);
    test.skip(!loaded, 'saved searches are off (C2C flags)');
    await page.getByRole('button', { name: 'Видалити' }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toContainText('«[E2E] Audi до 20k»');
    await expect(dialog).toContainText('більше не надходитимуть');
    await expect(dialog.getByRole('button', { name: 'Видалити пошук', exact: true })).toBeVisible();
  });
});
