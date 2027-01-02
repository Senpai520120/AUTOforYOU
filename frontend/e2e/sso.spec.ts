/**
 * E2E: login via SSO (Keycloak + Active Directory, task SSO-1). @sso
 *
 * Needed: the Users & Roles stack in AD mode (Keycloak on localhost:8080), the AUTOforYOU stack with
 * docker-compose.sso.yml and the user ad_alice@corp.example.test (e2e_seed creates it with OIDC_ENABLED; the
 * email must be as in AD, so not @e2e.test).
 * Without E2E_SSO=1 the scenario is skipped.
 * Run: E2E_SSO=1 npx playwright test e2e/sso.spec.ts --project=chromium --no-deps
 */
import { test, expect } from './fixtures';

const GUEST = { cookies: [], origins: [] };
const AD_USER = 'ad_alice';
const AD_EMAIL = 'ad_alice@corp.example.test';
// The password of the AD test accounts of the Users & Roles stack (not a secret, for dev only).
const AD_PASSWORD = 'demo-password-123';

test.describe('Login via SSO @sso', () => {
  test.skip(process.env.E2E_SSO !== '1', 'E2E_SSO не задано: потрібні Keycloak і docker-compose.sso.yml');
  test.use({ storageState: GUEST });

  test('/login → «Увійти через SSO» → Keycloak (ad_alice) → login into the own account', async ({ page }) => {
    await page.goto('/login?next=%2Fme');
    await page.getByRole('link', { name: 'Увійти через SSO' }).click();

    await expect(page).toHaveURL(/localhost:8080\/realms\/myapp\//);
    await page.locator('#username').fill(AD_USER);
    await page.locator('#password').fill(AD_PASSWORD);
    await page.locator('#kc-login').click();

    await expect(page).toHaveURL(/localhost\/me$/);
    await expect(page.getByRole('main').getByText(AD_EMAIL).first()).toBeVisible();
    const profile = await page.request.get('/api/v1/auth/profile/');
    expect(profile.status()).toBe(200);
    expect((await profile.json()).email).toBe(AD_EMAIL);
  });

  test('wrong AD password → we stay on Keycloak, there is no session on the site', async ({ page }) => {
    await page.goto('/login');
    await page.getByRole('link', { name: 'Увійти через SSO' }).click();
    await page.locator('#username').fill(AD_USER);
    await page.locator('#password').fill('wrong-password');
    await page.locator('#kc-login').click();

    await expect(page).toHaveURL(/localhost:8080\/realms\/myapp\//);
    const profile = await page.request.get('/api/v1/auth/profile/');
    expect(profile.status()).toBe(401);
  });
});
