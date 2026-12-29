/**
 * E2E: frontend error reports to monitoring (task 7.6, 08-Q17).
 *
 * The endpoint `POST /api/v1/monitoring/client-errors/` accepts a minimal report without session and CSRF;
 * the client_errors limit per IP (20/hour by default) — the 429 test goes last.
 */
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] } });

const URL = '/api/v1/monitoring/client-errors/';

test.describe.serial('Frontend error monitoring', () => {
  test('success: error page with a «На головну» link sends a report', async () => {
    // A render error in the e2e stack should not be triggered without a test page: the browser does not intercept
    // SSR requests to the API, and client pages handle API errors themselves.
    test.fixme(true, '7.6-error-page → 7.6b (тестова ситуація для error.tsx)');
  });

  test('success: report from a site page (same origin, no cookie) → 204', async ({ page }) => {
    await page.goto('/');
    const status = await page.evaluate(async (url) => {
      const resp = await fetch(url, {
        method: 'POST', keepalive: true, credentials: 'omit',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: '[E2E] test error', digest: 'e2e', path: '/local/1', component: 'frontend' }),
      });
      return resp.status;
    }, URL);
    expect(status).toBe(204);
  });

  test('bypass: garbage JSON → 400; GET → 405; a flood of requests → 429', async ({ request }) => {
    const bad = await request.post(URL, { data: { msg: 'no message field' } });
    expect(bad.status()).toBe(400);
    const huge = await request.post(URL, { data: { message: 'x', digest: 'y'.repeat(5000) } });
    expect(huge.status()).toBe(400);
    expect((await request.get(URL)).status()).toBe(405);
    let last = 0;
    for (let i = 0; i < 25 && last !== 429; i++) {
      last = (await request.post(URL, { data: { message: `[E2E] flood ${i}` } })).status();
    }
    expect(last).toBe(429);
  });
});
