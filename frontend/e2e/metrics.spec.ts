/**
 * E2E: клієнтські лічильники без ПДн (задача 8.7).
 * Значення лічильників з браузера не читаються (окремого API немає, адмінка — лише для admin-ролі),
 * тому перевіряємо контракт запиту: один POST з {key}, без cookie, відмова на чужий ключ, стійкість до збою.
 */
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { fillCalcForm } from './helpers/calc-form';

test.use({ storageState: { cookies: [], origins: [] } });

const isMetric = (r: { url(): string; method(): string }) =>
  r.url().includes('/api/v1/metrics/event/') && r.method() === 'POST';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem('cookie_consent', 'necessary'));
});

test('відкриття /calculator надсилає один POST {key:calculator_visit} без cookie, перезавантаження — не надсилає', async ({ page }) => {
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

test('відкриття лендингу надсилає один POST {key:landing_visit} без cookie, перезавантаження — не надсилає', async ({ page }) => {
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

test('збій сервера лічильників не ламає калькулятор', async ({ page }) => {
  await page.route(/\/api\/v1\/metrics\/event\//, (route) => route.abort());
  await page.goto('/calculator');
  await expect(page.getByRole('button', { name: 'Розрахувати' })).toBeVisible();
  const resp = page.waitForResponse((r) => r.url().includes('/api/v1/pricing/calculate/') && r.request().method() === 'POST');
  await fillCalcForm(page);
  await page.getByRole('button', { name: 'Розрахувати' }).click();
  expect((await resp).status()).toBe(201);
  await expect(page.getByTestId('calc-result')).toBeVisible();
  // ошибки калькулятора, а не любой role=alert: его дают и демо-баннер, и анонсер маршрутов Next
  await expect(page.getByTestId('calc-error')).toHaveCount(0);
  await expect(page.getByText('Не вдалося завантажити калькулятор')).toHaveCount(0);
});

test('ручний POST з чужим ключем відхилено 400', async ({ page, request }) => {
  await page.goto('/calculator');
  const url = '/api/v1/metrics/event/';
  for (const body of [{ key: 'lead' }, { key: 'registration' }, { key: 'calculator_visit', user: 1 }]) {
    const r = await request.post(url, { data: body });
    expect(r.status(), JSON.stringify(body)).toBe(400);
  }
  const ok = await request.post(url, { data: { key: 'mobile_bar_click' } });
  expect(ok.status()).toBe(204);
});

test('відкриття головної надсилає один POST {key:home_visit}, повторний рендер без навігації — не надсилає', async ({ page }) => {
  const reqPromise = page.waitForRequest(isMetric);
  await page.goto('/');
  const req = await reqPromise;
  expect(req.postDataJSON()).toEqual({ key: 'home_visit' });
  const headers = await req.allHeaders();
  expect(headers['cookie']).toBeUndefined();
  expect(headers['authorization']).toBeUndefined();

  // перезавантаження в тій самій вкладці (sessionStorage лишається) не дає другого візиту
  await expectNoRequest(page, isMetric, async () => {
    await page.reload();
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  });
});

test('клік по hero-кнопці головної надсилає рівно один POST {key:home_cta_hero}', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  const reqPromise = page.waitForRequest((r) => isMetric(r) && r.postDataJSON()?.key === 'home_cta_hero');
  await page.getByRole('link', { name: 'Порахувати вартість' }).click();
  expect((await reqPromise).postDataJSON()).toEqual({ key: 'home_cta_hero' });
});

test('клік по «Детальніше» в блоці кроків надсилає {key:home_cta_steps}', async ({ page }) => {
  await page.goto('/');
  const link = page.getByTestId('home-steps-link');
  test.skip((await link.count()) === 0, 'немає опублікованих кроків «Як працює пригон»');
  const reqPromise = page.waitForRequest((r) => isMetric(r) && r.postDataJSON()?.key === 'home_cta_steps');
  await link.click();
  expect((await reqPromise).postDataJSON()).toEqual({ key: 'home_cta_steps' });
});

test('клік не по посиланню в блоці головної метрику не надсилає', async ({ page }) => {
  await page.goto('/');
  const heading = page.getByRole('heading', { level: 2, name: 'Що входить у розрахунок' });
  await expect(heading).toBeVisible();
  await expectNoRequest(page, (r) => isMetric(r) && r.postDataJSON()?.key === 'home_cta_cost', async () => {
    await heading.click();
  });
});

test('ключ клієнта, якого немає в whitelist (home_cta_unknown), відхилено 400', async ({ page, request }) => {
  await page.goto('/');
  const r = await request.post('/api/v1/metrics/event/', { data: { key: 'home_cta_unknown' } });
  expect(r.status()).toBe(400);
});
