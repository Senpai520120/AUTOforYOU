/**
 * Smoke after deploy (task 7.5, 23-P54): read only, without login and without data writes.
 * Against the production site: E2E_BASE_URL=https://<domain> E2E_ALLOW_REMOTE=1 npx playwright test
 * --project=smoke
 *
 * WAVE-1 state (lots, B2B, dealers, containers frozen): /listings, /b2b and /api/calculate/ return 404.
 * The section «Оголошення по Україні» depends on the C2C_ENABLED flag: the mode is read from GET
 * /api/v1/site-settings/.
 *
 * Scenarios with the tag @backend-down run only with E2E_BACKEND_STOPPED=1 (CI stops the backend with the
 * command
 * `docker compose stop backend`): `E2E_BACKEND_STOPPED=1 npx playwright test --project=smoke --grep
 * @backend-down`.
 */
import { test, expect } from './fixtures';

const SOON = 'Авто в Україні — незабаром';
const BACKEND_STOPPED = process.env.E2E_BACKEND_STOPPED === '1';

test.use({ storageState: { cookies: [], origins: [] } });

test.describe('Smoke: public pages @smoke', () => {
  test.skip(BACKEND_STOPPED, 'backend остановлен намеренно: работает только @backend-down');

  for (const path of ['/', '/calculator', '/how-it-works', '/privacy', '/terms']) {
    test(`${path} → 200 @smoke`, async ({ page }) => {
      const resp = await page.goto(path, { waitUntil: 'domcontentloaded' });
      expect(resp?.status()).toBe(200);
    });
  }

  test('/healthz → 200 @smoke', async ({ request }) => {
    expect((await request.get('/healthz')).status()).toBe(200);
  });

  test('the home page has a <title> @smoke', async ({ page }) => {
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    await expect(page).toHaveTitle(/AUTOforYOU/);
  });
});

test.describe('Smoke: frozen modules give 404 @smoke', () => {
  test.skip(BACKEND_STOPPED, 'backend остановлен намеренно: работает только @backend-down');

  for (const path of ['/listings', '/b2b']) {
    test(`${path} → 404 @smoke`, async ({ page }) => {
      const resp = await page.goto(path, { waitUntil: 'domcontentloaded' });
      expect(resp?.status()).toBe(404);
    });
  }

  test('/api/calculate/ → 404 @smoke', async ({ request }) => {
    expect((await request.get('/api/calculate/')).status()).toBe(404);
  });
});

test.describe('Smoke: the section «Оголошення по Україні» by the C2C_ENABLED flag @smoke', () => {
  test.skip(BACKEND_STOPPED, 'backend остановлен намеренно: работает только @backend-down');

  test('catalog and /ua match the flag from site-settings @smoke', async ({ page, request }) => {
    const settings = await request.get('/api/v1/site-settings/');
    expect(settings.status()).toBe(200);
    const { c2c_enabled: c2cEnabled } = (await settings.json()) as { c2c_enabled: boolean };
    expect(typeof c2cEnabled).toBe('boolean');

    const catalog = await request.get('/api/v1/local/listings/');
    const resp = await page.goto('/ua', { waitUntil: 'domcontentloaded' });
    if (c2cEnabled) {
      expect(catalog.status()).toBe(200);
      expect(resp?.status()).toBe(200);
      await expect(page.getByRole('heading', { name: SOON })).toHaveCount(0);
    } else {
      expect(catalog.status()).toBe(404);
      await expect(page.getByRole('heading', { name: SOON })).toBeVisible();
    }
  });
});

// backend stopped: nginx returns JSON 503 for /api/, the frontend stays up. The home page renders without the
// API
// (serverGet returns null, the blocks show fallback text), the calculator loads the rates in the browser and
// shows its own error.
// A raw 502/503 page of nginx must not appear in either case.
test.describe('Smoke: backend stopped @backend-down', () => {
  test.skip(!BACKEND_STOPPED, 'нужен E2E_BACKEND_STOPPED=1 (в CI после `docker compose stop backend`)');

  test('home: a styled page, not a raw nginx error @backend-down', async ({ page }) => {
    const resp = await page.goto('/', { waitUntil: 'domcontentloaded' });
    expect(resp?.status()).toBe(200);
    await expect(page).toHaveTitle(/AUTOforYOU/);
    await expect(page.getByRole('button', { name: 'Порахувати вартість' })).toBeVisible();
    await expect(page.locator('body')).not.toContainText(/Bad Gateway|Service Unavailable|nginx/i);
  });

  test('/calculator: a styled message about the loading error @backend-down', async ({ page }) => {
    // The first nginx request to the stopped backend waits for proxy_connect_timeout (measured locally: ~38 s),
    // then 503.
    test.setTimeout(120_000);
    const resp = await page.goto('/calculator', { waitUntil: 'domcontentloaded' });
    expect(resp?.status()).toBe(200);
    await expect(page.getByRole('alert').filter({ hasText: 'Не вдалося завантажити калькулятор' })).toBeVisible({ timeout: 90_000 });
    await expect(page.locator('body')).not.toContainText(/Bad Gateway|Service Unavailable|nginx/i);
  });
});
