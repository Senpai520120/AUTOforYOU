/**
 * E2E: client-side counters without PII (task 8.7).
 * The counter values cannot be read from the browser (there is no separate API, the admin is for the admin
 * role only),
 * so we check the request contract: one POST with {key}, no cookie, rejection of a foreign key, resilience to
 * a failure.
 */
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { fillCalcForm } from './helpers/calc-form';

test.use({ storageState: { cookies: [], origins: [] } });

const isMetric = (r: { url(): string; method(): string }) =>
  r.url().includes('/api/v1/metrics/event/') && r.method() === 'POST';

test('opening /calculator sends one POST {key:calculator_visit} without a cookie, a reload does not send', async ({ page }) => {
  const reqPromise = page.waitForRequest(isMetric);
  await page.goto('/calculator');
  const req = await reqPromise;
  expect(req.postDataJSON()).toEqual({ key: 'calculator_visit' });
  const headers = await req.allHeaders();
  expect(headers['cookie']).toBeUndefined();
  expect(headers['authorization']).toBeUndefined();

  await expectNoRequest(page, isMetric, async () => {
    await page.reload();
    await expect(page.getByRole('button', { name: 'Розрахувати' })).toBeVisible();
  });
});

test('opening the landing page sends one POST {key:landing_visit} without a cookie, a reload does not send', async ({ page }) => {
  const reqPromise = page.waitForRequest(isMetric);
  await page.goto('/prigon/e2e-toyota-camry');
  const req = await reqPromise;
  expect(req.postDataJSON()).toEqual({ key: 'landing_visit' });
  const headers = await req.allHeaders();
  expect(headers['cookie']).toBeUndefined();
  expect(headers['authorization']).toBeUndefined();

  await expectNoRequest(page, isMetric, async () => {
    await page.reload();
    await expect(page.getByTestId('landing-h1')).toBeVisible();
  });
});

test('a failure of the counter server does not break the calculator', async ({ page }) => {
  await page.route(/\/api\/v1\/metrics\/event\//, (route) => route.abort());
  await page.goto('/calculator');
  await expect(page.getByRole('button', { name: 'Розрахувати' })).toBeVisible();
  const resp = page.waitForResponse((r) => r.url().includes('/api/v1/pricing/calculate/') && r.request().method() === 'POST');
  await fillCalcForm(page);
  await page.getByRole('button', { name: 'Розрахувати' }).click();
  expect((await resp).status()).toBe(201);
  await expect(page.getByTestId('calc-result')).toBeVisible();
  // calculator errors, not any role=alert: the demo banner and the Next route announcer also use it
  await expect(page.getByTestId('calc-error')).toHaveCount(0);
  await expect(page.getByText('Не вдалося завантажити калькулятор')).toHaveCount(0);
});

test('a manual POST with a foreign key is rejected with 400', async ({ page, request }) => {
  await page.goto('/calculator');
  const url = '/api/v1/metrics/event/';
  for (const body of [{ key: 'lead' }, { key: 'registration' }, { key: 'calculator_visit', user: 1 }]) {
    const r = await request.post(url, { data: body });
    expect(r.status(), JSON.stringify(body)).toBe(400);
  }
  const ok = await request.post(url, { data: { key: 'mobile_bar_click' } });
  expect(ok.status()).toBe(204);
});

test('opening the home page sends one POST {key:home_visit}, a repeated render without navigation does not send', async ({ page }) => {
  const reqPromise = page.waitForRequest(isMetric);
  await page.goto('/');
  const req = await reqPromise;
  expect(req.postDataJSON()).toEqual({ key: 'home_visit' });
  const headers = await req.allHeaders();
  expect(headers['cookie']).toBeUndefined();
  expect(headers['authorization']).toBeUndefined();

  // a reload in the same tab (sessionStorage stays) does not send a second visit
  await expectNoRequest(page, isMetric, async () => {
    await page.reload();
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  });
});

test('a click on the home hero button sends exactly one POST {key:home_cta_hero}', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  const reqPromise = page.waitForRequest((r) => isMetric(r) && r.postDataJSON()?.key === 'home_cta_hero');
  const form = page.getByTestId('hero-import-form');
  await form.getByLabel('Ціна лоту, $').fill('8500');
  await form.getByLabel('Об’єм двигуна, л').selectOption('2000');
  await form.getByLabel('Рік випуску').fill('2019');
  await page.getByRole('button', { name: 'Порахувати вартість' }).click();
  expect((await reqPromise).postDataJSON()).toEqual({ key: 'home_cta_hero' });
});

test('a click not on a link in the home block does not send the metric', async ({ page }) => {
  await page.goto('/');
  const heading = page.getByRole('heading', { level: 2, name: /^(Два напрямки|З чого почати)$/ });
  await expect(heading).toBeVisible();
  await expectNoRequest(page, (r) => isMetric(r) && r.postDataJSON()?.key === 'home_cta_directions', async () => {
    await heading.click();
  });
});

test('a client key that is not in the whitelist (home_cta_unknown) is rejected with 400', async ({ page, request }) => {
  await page.goto('/');
  const r = await request.post('/api/v1/metrics/event/', { data: { key: 'home_cta_unknown' } });
  expect(r.status()).toBe(400);
});
