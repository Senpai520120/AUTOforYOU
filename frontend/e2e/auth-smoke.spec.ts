import { test, expect, storageStatePath } from './fixtures';

test.describe('Authorization — smoke', () => {
  test.describe('buyer with storageState', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('sees own email on /me', async ({ page }) => {
      await page.goto('/me');
      await expect(page).toHaveURL(/\/me/);
      await expect(page.getByText('buyer@e2e.test').first()).toBeVisible();
    });
  });

  test.describe('guest', () => {
    test.use({ storageState: { cookies: [], origins: [] } });

    test('on /me is redirected to /login', async ({ page }) => {
      await page.goto('/me');
      await expect(page).toHaveURL(/\/login/);
    });
  });
});

test.describe('Mobile stub @mobile', () => {
  test('home page opens', async ({ page }) => {
    const resp = await page.goto('/');
    expect(resp?.ok()).toBeTruthy();
    await expect(page.locator('body')).toBeVisible();
  });
});
