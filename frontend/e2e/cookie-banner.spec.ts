/**
 * E2E: cookie consent banner (23-P7). The banner is NOT suppressed here.
 */
import { test, expect } from './fixtures';

test.use({ cookieBanner: true, storageState: { cookies: [], origins: [] } });

const BANNER = 'Налаштування файлів cookie';

/** Level from localStorage: the value is now JSON {level, version, ts} (task 1.14). */
const storedLevel = (page: import('@playwright/test').Page) =>
  page.evaluate(() => {
    const raw = localStorage.getItem('cookie_consent');
    return raw === null ? null : (JSON.parse(raw) as { level: string }).level;
  });

test.describe('Cookie banner (23-P7)', () => {
  test('first visit: banner visible', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('dialog', { name: BANNER })).toBeVisible();
  });

  for (const [button, stored, label] of [
    ['Лише необхідні', 'necessary', 'Лише необхідні'],
    ['Прийняти всі', 'all', 'Прийняті всі'],
  ] as const) {
    test(`«${button}» ховає банер і запам'ятовується (${stored})`, async ({ page }) => {
      await page.goto('/');
      const banner = page.getByRole('dialog', { name: BANNER });
      await banner.getByRole('button', { name: button }).click();
      await expect(banner).toBeHidden();
      expect(await storedLevel(page)).toBe(stored);

      await page.reload();
      // The banner is not rendered before hydration, so "no banner" right after reload
      // proves nothing. First wait for the hydrated state on /cookies.
      await page.goto('/cookies');
      await expect(page.locator('strong', { hasText: label })).toBeVisible();
      await expect(page.getByRole('dialog', { name: BANNER })).toHaveCount(0);
      expect(await storedLevel(page)).toBe(stored);
    });
  }

  test('/cookies: the current choice is shown and can be changed', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('dialog', { name: BANNER }).getByRole('button', { name: 'Лише необхідні' }).click();

    await page.goto('/cookies');
    await expect(page.locator('strong', { hasText: 'Лише необхідні' })).toBeVisible();

    await page.getByRole('button', { name: 'Прийняти всі' }).click();
    await expect(page.locator('strong', { hasText: 'Прийняті всі' })).toBeVisible();
    expect(await storedLevel(page)).toBe('all');
  });

  test('/cookies: «Відкликати згоду» returns the banner and resets the choice', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('dialog', { name: BANNER }).getByRole('button', { name: 'Прийняти всі' }).click();

    await page.goto('/cookies');
    await expect(page.locator('strong', { hasText: 'Прийняті всі' })).toBeVisible();
    await page.getByRole('button', { name: 'Відкликати згоду' }).click();

    await expect(page.getByRole('dialog', { name: BANNER })).toBeVisible();
    await expect(page.locator('strong', { hasText: 'ще не зроблено' })).toBeVisible();
    expect(await page.evaluate(() => localStorage.getItem('cookie_consent'))).toBeNull();
  });

  test('before consent there are no requests to third-party domains (except images)', async ({ page, baseURL }) => {
    const siteHost = new URL(baseURL!).hostname;
    const isThirdParty = (r: { url(): string; resourceType(): string }) => {
      if (r.resourceType() === 'image') return false;
      const u = new URL(r.url());
      if (u.protocol === 'data:' || u.protocol === 'blob:') return false;
      // We compare the host without the port: the API may be on another port of the same host.
      return u.hostname !== siteHost;
    };

    const hits: string[] = [];
    page.on('request', (r) => {
      if (isThirdParty(r)) hits.push(`${r.resourceType()} ${r.url()}`);
    });

    for (const path of ['/', '/ua', '/calculator']) {
      await page.goto(path);
      await expect(page.getByRole('dialog', { name: BANNER })).toBeVisible();
    }
    expect(await page.evaluate(() => localStorage.getItem('cookie_consent'))).toBeNull();
    expect(hits, `Сторонні запити до згоди: ${hits.join(', ')}`).toEqual([]);
  });
});

// Task 6.8: the banner does not depend on the site-settings response. The banner's contribution to LCP is
// checked by Lighthouse
// (PROGRESS, 6.8): without throttling in Playwright the LCP candidate in the banner is not reproduced,
// so the autotest would be empty.
test.describe('Cookie banner: without site-settings (6.8)', () => {
  test.use({ viewport: { width: 375, height: 812 } });

  test('site-settings unavailable: banner is still shown and works', async ({ page }) => {
    await page.route('**/api/v1/site-settings/', (route) => route.abort());
    await page.goto('/calculator');
    const banner = page.getByRole('dialog', { name: BANNER });
    await expect(banner).toBeVisible();
    await banner.getByRole('button', { name: 'Лише необхідні' }).click();
    await expect(banner).toBeHidden();
    expect(await storedLevel(page)).toBe('necessary');
  });
});
