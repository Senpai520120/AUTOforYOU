import { expect, test } from './fixtures';

/**
 * Security headers of nginx (task 7.1, 12-S3, 01-S9, C7).
 * HTTP stand (TLS_MODE=off): all checks except TLS. TLS stand (TLS_MODE=selfsigned) is started
 * with E2E_TLS_STAND=1 and E2E_BASE_URL=https://localhost, project `tls` in playwright.config.ts.
 */
const TLS_STAND = process.env.E2E_TLS_STAND === '1';

// /me for a guest - redirect 307 from proxy.ts: nginx headers must be there too.
const PAGES: Array<[string, number]> = [['/', 200], ['/login', 200], ['/me', 307], ['/calculator', 200]];

for (const [path, expectedStatus] of PAGES) {
  test(`7.1 сторінка ${path}: CSP, X-Frame-Options, nosniff, Referrer-Policy`, async ({ request }) => {
    const res = await request.get(path, { maxRedirects: 0 });
    expect(res.status()).toBe(expectedStatus);
    const h = res.headers();
    expect(h['content-security-policy']).toContain("frame-ancestors 'none'");
    expect(h['content-security-policy']).toContain("object-src 'none'");
    expect(h['x-frame-options']).toBe('DENY');
    expect(h['x-content-type-options']).toBe('nosniff');
    expect(h['referrer-policy']).toBe('strict-origin-when-cross-origin');
    expect(h['permissions-policy']).toContain('camera=()');
    expect(h['server']).not.toMatch(/\d/); // server_tokens off: no version number
    expect(h['x-powered-by']).toBeUndefined();
    expect(h['cross-origin-opener-policy']).toBe('same-origin-allow-popups');
  });
}

test('the app manifest and its icons are served, and the CSP allows them', async ({ request }) => {
  const home = await request.get('/');
  // No manifest-src or separate rule for icons: both fall back to the site's own origin.
  expect(home.headers()['content-security-policy']).toContain("default-src 'self'");
  expect(home.headers()['content-security-policy']).not.toContain('manifest-src');

  const res = await request.get('/manifest.webmanifest');
  expect(res.status()).toBe(200);
  const manifest = await res.json();
  expect(manifest).toMatchObject({ short_name: 'AUTOforYOU', start_url: '/', display: 'standalone' });
  for (const src of [...manifest.icons.map((icon: { src: string }) => icon.src), '/apple-icon']) {
    const icon = await request.get(src);
    expect(icon.status(), src).toBe(200);
    expect(icon.headers()['content-type'], src).toBe('image/png');
  }
});

test('7.1 /password-reset keeps Referrer-Policy: no-referrer from Next (1.7)', async ({ request }) => {
  const res = await request.get('/password-reset/confirm', { maxRedirects: 0 });
  expect(res.headers()['referrer-policy']).toBe('no-referrer');
});

test('7.1 /api, /static and /media also with nosniff, without duplicate headers', async ({ request }) => {
  const api = await request.get('/api/v1/auth/csrf/');
  expect(api.headers()['x-content-type-options']).toBe('nosniff');
  expect(api.headers()['x-frame-options']).toBe('DENY');
  // Django's own value, once: a repeated header would arrive as "a, b".
  expect(api.headers()['cross-origin-opener-policy']).toBe('same-origin');

  const media = await request.get('/media/e2e-no-such-file.jpg');
  expect(media.status()).toBe(404);
  expect(media.headers()['x-content-type-options']).toBe('nosniff');
  expect(media.headers()['content-security-policy']).toBe("default-src 'none'; sandbox");

  const stat = await request.get('/static/admin/css/base.css');
  expect(stat.status()).toBe(200);
  expect(stat.headers()['x-content-type-options']).toBe('nosniff');
});

test('7.1 HSTS is not served over http', async ({ request }) => {
  test.skip(TLS_STAND, 'на TLS-стенді HSTS обов’язковий (тест нижче)');
  const res = await request.get('/', { maxRedirects: 0 });
  expect(res.headers()['strict-transport-security']).toBeUndefined();
});

test('7.1 no CSP violations in the console of the home page and the calculator', async ({ page }) => {
  const violations: string[] = [];
  page.on('console', (msg) => {
    if (/Content Security Policy|Content-Security-Policy/i.test(msg.text())) violations.push(msg.text());
  });
  for (const path of ['/', '/calculator']) {
    await page.goto(path);
    await page.waitForLoadState('networkidle');
  }
  expect(violations).toEqual([]);
});

test('7.1 /login cannot be embedded in an iframe of a foreign site (clickjacking, C7)', async ({ page, baseURL, browserName }) => {
  test.skip(browserName !== 'chromium', 'URL заблокованого фрейму перевіряється лише в Chromium');
  await page.route('http://embed.example.test/', (route) =>
    route.fulfill({
      contentType: 'text/html',
      body: `<iframe id="f" src="${baseURL}/login" width="600" height="400"></iframe>`,
    }),
  );
  await page.goto('http://embed.example.test/');
  await expect
    .poll(() => page.frames().map((f) => f.url()).join(' '), { timeout: 10_000 })
    .toContain('chrome-error');
  expect(page.frames().some((f) => f.url().endsWith('/login'))).toBe(false);
});

test('7.1 a request larger than NGINX_MAX_BODY_SIZE on /api/ -> 413 with JSON detail', async ({ request }) => {
  const res = await request.post('/api/v1/auth/token/', {
    headers: { 'content-type': 'application/octet-stream' },
    data: Buffer.alloc(25 * 1024 * 1024),
  });
  expect(res.status()).toBe(413);
  expect(res.headers()['content-type']).toContain('application/json');
  expect(typeof (await res.json()).detail).toBe('string');
});

// On the e2e stack NGINX_AUTH_RATE=6000r/m (docker-compose.e2e.yml), the production limit does not apply
// here.
// Checked on the rendered config via `docker run nginx:alpine` (PROGRESS 7.1): the 12th request -> 429 JSON.
test.fixme('7.1-429: 12 fast POST /api/v1/auth/token/ -> 429 JSON -> separate stand with production NGINX_AUTH_RATE', async () => {});

test.describe('TLS stand (TLS_MODE=selfsigned)', () => {
  test.skip(!TLS_STAND, 'потрібен E2E_TLS_STAND=1 і https-стенд');

  test('7.1 https serves HSTS without preload (by default)', async ({ request }) => {
    const res = await request.get('/', { maxRedirects: 0 });
    const hsts = res.headers()['strict-transport-security'];
    expect(hsts).toMatch(/^max-age=\d+$/);
    expect(hsts).not.toContain('preload');
  });

  test('7.1 http://localhost/listings -> 301 to https', async ({ playwright }) => {
    const ctx = await playwright.request.newContext();
    const res = await ctx.get('http://localhost/listings', { maxRedirects: 0 });
    expect(res.status()).toBe(301);
    expect(res.headers()['location']).toBe('https://localhost/listings');
    await ctx.dispose();
  });
});
