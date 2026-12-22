/**
 * E2E: open-redirect через ?next= на /login (задача 10.30, аудит F). Покупатель входит с вредным next —
 * попадает на /me, запросов к evil.example нет. Логика — lib/safe-next.ts.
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

test.describe('safeNext на /login', () => {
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
