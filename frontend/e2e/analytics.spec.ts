/**
 * E2E: GA4, PostHog and Cloudflare Web Analytics (task 3.5, 🔒).
 *
 * IDs are not set in the e2e stack, so the public settings are replaced via page.route (analytics field),
 * and the provider scripts are stubs: the tests do not go out to the network. The IDs set on the client,
 * and the stand's CSP, which is built without analytics domains (they are added only when IDs are set in
 * .env),
 * would not let the stubs in, so CSP is disabled. Domains in CSP when IDs are present are checked by the CI
 * step
 * "nginx -t for every TLS_MODE". Test IDs are deliberately not like real keys (gitleaks).
 */
import { gunzipSync } from 'node:zlib';
import type { Page, Request } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { fillCalcForm } from './helpers/calc-form';

test.use({ cookieBanner: true, storageState: { cookies: [], origins: [] }, bypassCSP: true });

const GA_ID = 'G-TEST000000';
const CF_TOKEN = 'CFTEST0000000000';
const POSTHOG_KEY = 'phc_TEST0000000000000000';
const BANNER = 'Налаштування файлів cookie';

const isGa = (r: Request) => /googletagmanager\.com|google-analytics\.com/.test(r.url());
const isPosthog = (r: Request) => /posthog\.com/.test(r.url());
const isCf = (r: Request) => /cloudflareinsights\.com/.test(r.url());

type Analytics = { ga4_id?: string; cloudflare_token?: string; posthog_key?: string };

async function mockProviders(
  page: Page,
  opts: { analytics: Analytics; blockScripts?: boolean; settings?: Record<string, unknown> },
) {
  await page.route('**/api/v1/site-settings/', async (route) => {
    const resp = await route.fetch();
    const json = await resp.json();
    await route.fulfill({ response: resp, json: { ...json, ...opts.settings, analytics: opts.analytics } });
  });
  for (const pattern of ['**/googletagmanager.com/**', '**/static.cloudflareinsights.com/**']) {
    await page.route(pattern, (route) =>
      opts.blockScripts
        ? route.abort()
        : route.fulfill({ contentType: 'application/javascript', body: '/* stub */' }));
  }
}

const choose = (page: Page, name: 'Лише необхідні' | 'Прийняти всі') =>
  page.getByRole('dialog', { name: BANNER }).getByRole('button', { name }).click();

const dataLayer = (page: Page) =>
  page.evaluate(() => JSON.stringify(((window as unknown as { dataLayer?: unknown[] }).dataLayer ?? []).map((e) => Array.from(e as ArrayLike<unknown>))));

const gaScripts = (page: Page) => page.locator('script[src*="googletagmanager.com"]');

async function calculate(page: Page) {
  await page.goto('/calculator');
  await fillCalcForm(page);
  await page.getByRole('button', { name: 'Розрахувати' }).click();
  await expect(page.getByRole('heading', { name: 'Залишити заявку брокеру' })).toBeVisible();
}

test.describe('PostHog: only after consent', () => {
  // The SDK sends nothing for an automated browser.
  test.use({ userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36' });

  test('nothing before the choice; then visits and clicks without the query and the text; nothing after withdrawal', async ({ page }) => {
    await page.addInitScript(() => {
      Object.defineProperty(navigator, 'webdriver', { get: () => false });
      Object.defineProperty(navigator, 'userAgentData', { get: () => undefined }); // names HeadlessChrome
    });
    await mockProviders(page, { analytics: { posthog_key: POSTHOG_KEY } });
    let sent = '';
    await page.route('https://*.posthog.com/**', async (route) => {
      const body = route.request().postDataBuffer();
      if (body) sent += (body[0] === 0x1f ? gunzipSync(body) : body).toString();
      await route.fulfill({ json: {}, headers: { 'access-control-allow-origin': '*' } });
    });
    const stored = () => page.evaluate(() => [...Object.keys(localStorage), ...Object.keys(sessionStorage), document.cookie].join(' '));

    await expectNoRequest(page, isPosthog, async () => {
      await page.goto('/calculator?secret=query-value&utm_source=utm-value&gclid=gclid-value');
      await expect(page.getByRole('dialog', { name: BANNER })).toBeVisible();
    });
    expect(await stored()).not.toContain('ph_');

    await choose(page, 'Прийняти всі');
    await expect.poll(() => sent).toContain('$pageview');
    await page.getByRole('heading', { level: 1 }).click();
    await page.getByRole('contentinfo').getByRole('link', { name: 'Контакти' }).click();
    await expect.poll(() => sent).toContain('$autocapture');
    await expect.poll(() => sent).toContain('/contacts');
    for (const secret of ['query-value', 'utm-value', 'gclid-value', 'Контакти', 'Калькулятор']) expect(sent).not.toContain(secret);
    expect(await page.evaluate(() => document.cookie)).not.toContain('ph_');

    await page.goto('/cookies');
    await expect.poll(() => sent).toContain('/cookies');
    expect(await stored()).toContain('ph_');
    await page.getByRole('button', { name: 'Відкликати згоду' }).click();
    await expect.poll(stored).not.toContain('ph_');
    await expectNoRequest(page, isPosthog, async () => {
      await page.getByRole('heading', { level: 1 }).click();
      await page.getByRole('contentinfo').getByRole('link', { name: 'Контакти' }).click();
      await expect(page).toHaveURL(/\/contacts$/);
    });
  });
});

test.describe('GA4: only after consent', () => {
  test('before the choice and after «Лише необхідні» there are no GA requests or scripts', async ({ page }) => {
    await mockProviders(page, { analytics: { ga4_id: GA_ID } });
    await expectNoRequest(page, isGa, async () => {
      await page.goto('/');
      await expect(page.getByRole('dialog', { name: BANNER })).toBeVisible();
      await expect(gaScripts(page)).toHaveCount(0);
      await choose(page, 'Лише необхідні');
      await expect(page.getByRole('dialog', { name: BANNER })).toBeHidden();
    });
    await expect(gaScripts(page)).toHaveCount(0);
    expect(await page.evaluate(() => typeof (window as unknown as { gtag?: unknown }).gtag)).toBe('undefined');
  });

  test('«Прийняти всі»: script requested, generate_lead event with source without personal data', async ({ page }) => {
    await mockProviders(page, { analytics: { ga4_id: GA_ID } });
    await page.goto('/');
    const scriptReq = page.waitForRequest((r) => r.url().includes('googletagmanager.com/gtag/js'));
    await choose(page, 'Прийняти всі');
    expect((await scriptReq).url()).toContain(`id=${GA_ID}`);
    await expect(gaScripts(page)).toHaveCount(1);

    await calculate(page);
    expect(await dataLayer(page)).toContain('calculator_calculate');

    const form = page.getByTestId('lead-form');
    await form.getByLabel("Ім'я").fill('[E2E] Аналітика');
    await form.getByLabel('Телефон').fill('067 765 43 21');
    await form.getByRole('button', { name: /Додати деталі/ }).click();
    await form.getByLabel('Email').fill('analytics@e2e.test');
    await form.getByLabel(/обробку персональних даних/).check();
    await form.getByLabel(/передачу моїх контактних даних партнеру/).check();
    await form.getByRole('button', { name: 'Надіслати' }).click();
    await expect(page.getByTestId('lead-success')).toBeVisible();

    const layer = await dataLayer(page);
    expect(layer).toContain('generate_lead');
    expect(layer).toContain('"source":"calculator"');
    for (const secret of ['Аналітика', '067', '765', 'analytics@e2e.test']) expect(layer).not.toContain(secret);
  });

  test('consent revoked on /cookies: _ga cookie deleted, sending off, no events are sent', async ({ page }) => {
    await mockProviders(page, { analytics: { ga4_id: GA_ID } });
    await page.goto('/');
    await choose(page, 'Прийняти всі');
    await expect(gaScripts(page)).toHaveCount(1);
    await page.evaluate(() => { document.cookie = '_ga=GA1.1.1.1; path=/'; document.cookie = '_ga_TEST=GS1; path=/'; });

    await page.goto('/cookies');
    await expect(gaScripts(page)).toHaveCount(1);
    await page.getByRole('button', { name: 'Відкликати згоду' }).click();

    await expect(gaScripts(page)).toHaveCount(0);
    // Consent Mode: GA is told that storage is forbidden.
    expect(await dataLayer(page)).toContain('"analytics_storage":"denied"');
    expect(await page.evaluate(() => document.cookie)).not.toMatch(/_ga/);
    expect(await page.evaluate((id) => (window as unknown as Record<string, unknown>)[`ga-disable-${id}`], GA_ID)).toBe(true);

    await calculate(page);
    expect(await dataLayer(page)).toBe('[]');
    await expect(gaScripts(page)).toHaveCount(0);
  });

  test('old consent "all" with a new version of the documents and reconsent: GA does not start (request race)', async ({ page }) => {
    await mockProviders(page, {
      analytics: { ga4_id: GA_ID },
      settings: { legal_docs_version: 'new', legal_docs_reconsent_required: true },
    });
    await page.addInitScript(() =>
      window.localStorage.setItem('cookie_consent', JSON.stringify({ level: 'all', version: 'old', ts: null })));
    await expectNoRequest(page, isGa, async () => {
      await page.goto('/');
      await expect(page.getByRole('dialog', { name: BANNER })).toBeVisible();
    });
    await expect(gaScripts(page)).toHaveCount(0);
  });

  test('address in GA without query: page_location and page_referrer contain no "?" and no tokens', async ({ page }) => {
    await mockProviders(page, { analytics: { ga4_id: GA_ID } });
    await page.goto('/');
    await choose(page, 'Прийняти всі');
    await expect(gaScripts(page)).toHaveCount(1);
    await page.goto('/calculator?conv=SECRETQ&q=SECRETSEARCH');
    await expect(page.getByRole('button', { name: 'Розрахувати' })).toBeVisible();
    await fillCalcForm(page);
    await page.getByRole('button', { name: 'Розрахувати' }).click();
    await expect(page.getByRole('heading', { name: 'Залишити заявку брокеру' })).toBeVisible();
    const layer = await dataLayer(page);
    const locations = [...layer.matchAll(/"page_(?:location|referrer)":"([^"]*)"/g)].map((m) => m[1]);
    expect(locations.length).toBeGreaterThan(0);
    for (const l of locations) expect(l).not.toContain('?');
    expect(layer).not.toContain('SECRET');
    expect(layer).toContain('"page_view"');
  });

  test('/verify-email: token removed from the address and does not reach GA', async ({ page }) => {
    await mockProviders(page, { analytics: { ga4_id: GA_ID } });
    await page.goto('/');
    await choose(page, 'Прийняти всі');
    await page.goto('/verify-email?uid=abc&token=SECRETTOK');
    await expect(page).toHaveURL(/\/verify-email$/);
    await expect(gaScripts(page)).toHaveCount(1);
    expect(await dataLayer(page)).not.toContain('SECRETTOK');
  });

  test('switching «Прийняти всі» → «Лише необхідні» on /cookies unloads GA', async ({ page }) => {
    await mockProviders(page, { analytics: { ga4_id: GA_ID } });
    await page.goto('/');
    await choose(page, 'Прийняти всі');
    await expect(gaScripts(page)).toHaveCount(1);
    await page.evaluate(() => { document.cookie = '_ga=GA1.1.1.1; path=/'; });
    await page.goto('/cookies');
    await expect(gaScripts(page)).toHaveCount(1);
    await page.getByRole('button', { name: 'Лише необхідні' }).click();
    await expect(gaScripts(page)).toHaveCount(0);
    expect(await page.evaluate(() => document.cookie)).not.toMatch(/_ga/);
    expect(await page.evaluate((id) => (window as unknown as Record<string, unknown>)[`ga-disable-${id}`], GA_ID)).toBe(true);
    // Repeated consent in the same tab: measurement resumes without a reload.
    await page.getByRole('button', { name: 'Прийняти всі' }).click();
    expect(await page.evaluate((id) => (window as unknown as Record<string, unknown>)[`ga-disable-${id}`], GA_ID)).toBe(false);
    expect(await dataLayer(page)).toContain('"analytics_storage":"granted"');
  });

  test('corrupted cookie_consent = "not selected", GA does not start', async ({ page }) => {
    await mockProviders(page, { analytics: { ga4_id: GA_ID } });
    await page.addInitScript(() => window.localStorage.setItem('cookie_consent', '{"level":"all"'));
    await expectNoRequest(page, isGa, async () => {
      await page.goto('/');
      // Enabled = hydrated: the banner itself is already in the server HTML.
      await expect(page.getByRole('button', { name: 'Прийняти всі' })).toBeEnabled();
    });
    await expect(gaScripts(page)).toHaveCount(0);
  });

  test('all IDs empty + «Прийняти всі»: nothing is loaded, no errors in console', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
    await mockProviders(page, { analytics: {} });
    await expectNoRequest(page, (r) => isGa(r) || isCf(r), async () => {
      await page.goto('/');
      await choose(page, 'Прийняти всі');
      await expect(page.getByRole('dialog', { name: BANNER })).toBeHidden();
    });
    await expect(page.locator('script[data-afy-analytics]')).toHaveCount(0);
    expect(errors.filter((e) => !/Failed to load resource/.test(e))).toEqual([]);
  });

  test('invalid ID format: provider disabled, nothing inserted', async ({ page }) => {
    await mockProviders(page, { analytics: { ga4_id: 'G-"><script>', cloudflare_token: 'bad token"' } });
    await expectNoRequest(page, (r) => isGa(r) || isCf(r), async () => {
      await page.goto('/');
      await choose(page, 'Прийняти всі');
      await expect(page.getByRole('dialog', { name: BANNER })).toBeHidden();
    });
    await expect(page.locator('script[data-afy-analytics]')).toHaveCount(0);
  });

  test('GA script blocked: calculator and lead form work', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (e) => pageErrors.push(e.message));
    await mockProviders(page, { analytics: { ga4_id: GA_ID }, blockScripts: true });
    await page.goto('/');
    await choose(page, 'Прийняти всі');
    await calculate(page);
    await expect(page.getByText('Сума орієнтовна')).toBeVisible();
    expect(pageErrors).toEqual([]);
  });
});

test.describe('Cloudflare Web Analytics: no cookie and no consent', () => {
  test('script loads before the choice, the loader sets no cookie itself, GA is not touched', async ({ page, context }) => {
    await mockProviders(page, { analytics: { cloudflare_token: CF_TOKEN } });
    const cfReq = page.waitForRequest((r) => r.url().includes('static.cloudflareinsights.com/beacon.min.js'));
    await expectNoRequest(page, isGa, async () => {
      await page.goto('/');
      await cfReq;
      await expect(page.getByRole('dialog', { name: BANNER })).toBeVisible();
    });
    await expect(page.locator('script[data-cf-beacon]')).toHaveAttribute('data-cf-beacon', `{"token":"${CF_TOKEN}"}`);
    const names = (await context.cookies()).map((c) => c.name);
    expect(names.filter((n) => n.startsWith('_ga') || n.startsWith('__cf'))).toEqual([]);
  });

  test('empty token: no requests to Cloudflare', async ({ page }) => {
    await mockProviders(page, { analytics: { ga4_id: GA_ID } });
    await expectNoRequest(page, isCf, async () => {
      await page.goto('/');
      // Enabled = hydrated: the banner itself is already in the server HTML.
      await expect(page.getByRole('button', { name: 'Прийняти всі' })).toBeEnabled();
    });
  });
});
