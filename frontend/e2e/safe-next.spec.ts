/**
 * E2E: open redirect via ?next= on /login (task 10.30, audit F). The buyer logs in with a harmful next -
 * lands on /me, there are no requests to evil.example. Logic - lib/safe-next.ts.
 */
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';

const GUEST = { cookies: [], origins: [] };

const EVIL_NEXT = [
  '//evil.example',
  '/%5Cevil.example',
  '/%09/evil.example',
  'javascript:alert(1)',
];

test.describe('safeNext on /login', () => {
  test.use({ storageState: GUEST });

  for (const next of EVIL_NEXT) {
    test(`next=${next} → /me, без запитів до evil.example`, async ({ page, loginPage }) => {
      await page.goto(`/login?next=${next}`);
      await loginPage.fill('buyer@e2e.test');
      await expectNoRequest(
        page,
        (r) => r.url().includes('evil.example'),
        async () => {
          await loginPage.submitButton.click();
          await expect(page).toHaveURL(/\/me$/);
        },
      );
      expect(new URL(page.url()).hostname).not.toContain('evil');
    });
  }
});
