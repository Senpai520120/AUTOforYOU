/**
 * E2E: the calculator builds the form from /api/v1/pricing/rates/, the demo banner — by is_demo from the API,
 * errors — as human messages without raw JSON (task 2.6: 23-P16, 23-P18, 09-Q3, Q5).
 */
import type { Page, Route } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import type { CalcRatesResponse, CalcResult } from '../lib/types';
import { CalculatorPage } from './pages/CalculatorPage';

test.use({ storageState: { cookies: [], origins: [] } });

const DEMO_TITLE = 'Тестові тарифи — розрахунок демонстраційний';
const isRates = (url: URL) => url.pathname.endsWith('/api/v1/pricing/rates/');
const isCalc = CalculatorPage.isCalcRequest;

async function patchRates(page: Page, patch: (body: CalcRatesResponse) => CalcRatesResponse) {
  await page.route(isRates, async (route: Route) => {
    const real = await route.fetch();
    await route.fulfill({ response: real, json: patch(await real.json()) });
  });
}

async function patchCalc(page: Page, patch: (body: CalcResult) => CalcResult) {
  await page.route('**/api/v1/pricing/calculate/', async (route: Route) => {
    const real = await route.fetch();
    await route.fulfill({ response: real, json: patch(await real.json()) });
  });
}

test.describe('Calculator: rate date and "not included" (9.51)', () => {
  test('the list of "not included" comes from the API and is shown under the result', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    const resp = await calculatorPage.calculate();
    const body = (await resp.json()) as CalcResult;
    expect(body.exclusions?.length).toBeGreaterThan(0);
    const block = page.getByTestId('calc-exclusions');
    await expect(block).toBeVisible();
    await expect(block.getByRole('listitem')).toHaveCount(body.exclusions!.length);
    await expect(block).toContainText(body.exclusions![0]);
  });

  test('rates are fresh: verification date without a red mark', async ({ page, calculatorPage }) => {
    await patchCalc(page, (b) => ({ ...b, fees_checked_on: '2026-11-06', fees_stale: false }));
    await calculatorPage.goto();
    await calculatorPage.calculate();
    await expect(page.getByTestId('fees-checked')).toContainText('06.11.2026');
    await expect(page.getByTestId('fees-stale')).toHaveCount(0);
  });

  test('verification older than 90 days: red mark instead of the date', async ({ page, calculatorPage }) => {
    await patchCalc(page, (b) => ({ ...b, fees_checked_on: '2026-06-01', fees_stale: true }));
    await calculatorPage.goto();
    await calculatorPage.calculate();
    await expect(page.getByTestId('fees-stale')).toContainText('01.06.2026');
    await expect(page.getByTestId('fees-checked')).toHaveCount(0);
  });

  test('no verification date (broker rates without a source): no claims about the date', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    const resp = await calculatorPage.calculate();
    expect(((await resp.json()) as CalcResult).fees_checked_on).toBeNull();
    await expect(calculatorPage.result).toBeVisible();
    await expect(page.getByTestId('fees-checked')).toHaveCount(0);
    await expect(page.getByTestId('fees-stale')).toHaveCount(0);
  });
});

test.describe('Calculator: reference data from the API', () => {
  test('F7: reference data loads together with the HTML, before JS, and only once', async ({ page, calculatorPage }) => {
    let calls = 0;
    page.on('request', (r) => { if (isRates(new URL(r.url()))) calls += 1; });
    let releaseJs = () => {};
    const jsHeld = new Promise<void>((resolve) => { releaseJs = resolve; });
    await page.route('**/_next/static/**/*.js*', async (route) => { await jsHeld; await route.continue(); });

    const options = page.waitForResponse((r) => isRates(new URL(r.url())));
    await page.goto('/calculator', { waitUntil: 'commit' });
    expect((await options).status()).toBe(200);
    await expect(calculatorPage.submitButton).toHaveCount(0); // no JS yet, so no form

    releaseJs();
    await expect(calculatorPage.submitButton).toBeVisible();
    expect(calls).toBe(1);
  });

  test('seed tariffs unverified — banner on the form and in the result', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    await expect(page.getByText(DEMO_TITLE)).toHaveCount(1);
    await calculatorPage.calculate();
    await expect(calculatorPage.result).toBeVisible();
    await expect(page.getByText(DEMO_TITLE)).toHaveCount(2);
  });

  test('is_demo:false in /rates/ and /calculate/ — no banner, the soft mark remains', async ({ page, calculatorPage }) => {
    await patchRates(page, (b) => ({ ...b, is_demo: false }));
    await patchCalc(page, (b) => ({ ...b, is_demo: false, rules_confirmed: false }));
    await calculatorPage.goto();
    await expect(calculatorPage.fuel).toBeVisible();
    await expect(page.getByTestId('demo-banner')).toHaveCount(0);
    await calculatorPage.calculate();
    await expect(calculatorPage.result).toBeVisible();
    await expect(page.getByTestId('demo-banner')).toHaveCount(0);
    await expect(calculatorPage.estimateNote).toContainText('Орієнтовний розрахунок');
  });

  test('Q5: rule verified and rates checked — no "approximate calculation" mark', async ({ page, calculatorPage }) => {
    await patchCalc(page, (b) => ({ ...b, is_demo: false, rules_confirmed: true }));
    await calculatorPage.goto();
    await calculatorPage.calculate();
    await expect(calculatorPage.result).toBeVisible();
    await expect(calculatorPage.estimateNote).not.toContainText('Орієнтовний розрахунок');
  });

  test('a port added in the admin appears in the select', async ({ page, calculatorPage }) => {
    await patchRates(page, (b) => {
      const o = b.options;
      return {
        ...b,
        options: {
          ...o,
          eu_ports: [...o.eu_ports, { value: 'rotterdam', label: 'Rotterdam' }],
          us_ports: o.us_ports.map((p) => ({ ...p, eu_ports: [...p.eu_ports, 'rotterdam'] })),
        },
      };
    });
    await calculatorPage.goto();
    await expect(page.getByLabel('Порт ЄС').locator('option[value="rotterdam"]')).toHaveCount(1);
  });

  test('empty reference data — "Calculator is not configured yet", no form', async ({ page, calculatorPage }) => {
    await patchRates(page, (b) => ({ ...b, options: { ...b.options, is_configured: false, auctions: [] } }));
    await calculatorPage.goto();
    await expect(page.getByTestId('calc-not-configured')).toContainText('Калькулятор ще не налаштовано');
    await expect(calculatorPage.submitButton).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Спробувати ще раз' })).toBeVisible();
  });

  test('2.18: "Clean" is selected, calculation goes with title_type=clean and the total differs from salvage', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    await page.getByText('Параметри збору аукціону').click(); // «Тип титулу» inside a collapsed <details>
    const titleSelect = page.getByLabel('Тип титулу');
    await expect(titleSelect.locator('option[value="clean"]')).toHaveText('Чистий (clean)');

    await titleSelect.selectOption('salvage');
    const salvage = (await (await calculatorPage.calculate()).json()) as CalcResult;

    await titleSelect.selectOption({ label: 'Чистий (clean)' });
    const reqPromise = page.waitForRequest(isCalc);
    const clean = (await (await calculatorPage.calculate()).json()) as CalcResult;
    expect(JSON.parse((await reqPromise).postData() ?? '{}').title_type).toBe('clean');
    await expect(calculatorPage.result).toBeVisible();
    expect(clean.breakdown.total_usd).not.toBe(salvage.breakdown.total_usd);
    expect(clean.breakdown.total_usd_full).not.toBe(salvage.breakdown.total_usd_full);
  });

  test('2.18: no clean tiers in the reference data — no "Clean" choice', async ({ page, calculatorPage }) => {
    await patchRates(page, (b) => ({
      ...b,
      options: { ...b.options, title_types: b.options.title_types.filter((t) => t.value !== 'clean') },
    }));
    await calculatorPage.goto();
    await page.getByText('Параметри збору аукціону').click();
    await expect(page.getByLabel('Тип титулу')).toBeVisible();
    await expect(page.getByLabel('Тип титулу').locator('option[value="clean"]')).toHaveCount(0);
  });

  test('only auction fee sets that exist can be chosen; a choice that became impossible moves', async ({ page, calculatorPage }) => {
    await patchRates(page, (b) => {
      const sets = [['copart', 'premium', 'secured', 'salvage'], ['iaai', 'non_member', 'unsecured', 'clean']]
        .map(([auction, member_type, payment_type, title_type]) => ({ auction, member_type, payment_type, title_type }));
      const option = (value: string) => ({ value, label: value });
      return {
        ...b,
        options: {
          ...b.options,
          auctions: ['copart', 'iaai'].map(option),
          member_types: ['premium', 'non_member'].map(option),
          payment_types: ['secured', 'unsecured'].map(option),
          title_types: ['salvage', 'clean'].map(option),
          combinations: sets,
        },
      };
    });
    await calculatorPage.goto();
    await page.getByText('Параметри збору аукціону').click();
    const member = page.getByLabel('Тип учасника');
    await expect(member.locator('option[value="non_member"]')).toBeDisabled();

    await page.getByLabel('Аукціон', { exact: true }).selectOption('iaai');
    await expect(member).toHaveValue('non_member');
    await expect(page.getByLabel('Тип оплати')).toHaveValue('unsecured');
    await expect(page.getByLabel('Тип титулу')).toHaveValue('clean');
    await expect(member.locator('option[value="premium"]')).toBeDisabled();
  });

  test('rate labels come from the response: petrol «Мито 10%», electric «Мито 0%»', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    await calculatorPage.calculate();
    await expect(page.getByRole('cell', { name: 'Мито 10%', exact: true })).toBeVisible();
    await calculatorPage.fuel.selectOption('electric');
    await calculatorPage.battery.fill('75');
    await calculatorPage.calculate();
    await expect(page.getByRole('cell', { name: 'Мито 0%', exact: true })).toBeVisible();
  });
});

test.describe('Calculator: errors without raw JSON', () => {
  const cases = [
    { status: 422, body: { error: 'not_configured', missing_count: 2 }, text: 'не налаштовано' },
    { status: 429, body: { detail: 'Request was throttled.' }, text: 'Забагато розрахунків' },
    { status: 500, body: { error: 'internal_error' }, text: 'Не вдалося виконати розрахунок' },
  ];
  for (const c of cases) {
    test(`${c.status} — «${c.text}»`, async ({ page, calculatorPage }) => {
      await page.route('**/api/v1/pricing/calculate/', (r) => r.fulfill({ status: c.status, json: c.body }));
      await calculatorPage.goto();
      await calculatorPage.submit();
      const alert = calculatorPage.error;
      await expect(alert).toContainText(c.text);
      await expect(alert).not.toContainText('{');
      await expect(alert).not.toContainText('missing');
      await expect(alert).not.toContainText('internal_error');
    });
  }

  test('400 — message under the field', async ({ page, calculatorPage }) => {
    await page.route('**/api/v1/pricing/calculate/', (r) =>
      r.fulfill({ status: 400, json: { engine_cc: ['Значення завелике.'] } }));
    await calculatorPage.goto();
    await calculatorPage.submit();
    await expect(calculatorPage.fieldError('engine_cc')).toHaveText('Значення завелике.');
  });
});

test.describe('Calculator from a lot page (09-Q3)', () => {
  const url = '/calculator?engine_cc=1800&fuel_type=diesel&year=2017&auction=iaai&listing=7';

  test('auction price empty, car parameters filled in', async ({ page, calculatorPage }) => {
    await page.goto(url);
    await expect(calculatorPage.price).toHaveValue('');
    await expect(calculatorPage.engineCc).toHaveValue('1800');
    await expect(calculatorPage.fuel).toHaveValue('diesel');
    await expect(calculatorPage.year).toHaveValue('2017');
    await expect(page.getByText('Вкажіть ставку на аукціоні в USD')).toBeVisible();
  });

  test('empty price — no request is sent', async ({ page, calculatorPage }) => {
    await page.goto(url);
    const price = calculatorPage.price;
    await expectNoRequest(page, isCalc, () => calculatorPage.submitButton.click());
    expect(await price.evaluate((el: HTMLInputElement) => el.validity.valueMissing)).toBe(true);
  });
});

test('@mobile calculator form without horizontal scroll at 375 px', async ({ page, calculatorPage }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await calculatorPage.goto();
  await expect(calculatorPage.fuel).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);
});

// 10.17: empty form with hints, client-side validation, Ukrainian names, money format uk-UA.
test.describe('Calculator: convenience (10.17)', () => {
  test('empty form: fields are empty with placeholder hints', async ({ calculatorPage }) => {
    await calculatorPage.goto();
    const price = calculatorPage.price;
    await expect(price).toHaveValue('');
    await expect(price).toHaveAttribute('placeholder', /Наприклад/);
    const cc = calculatorPage.engineCc;
    await expect(cc).toHaveValue('');
    const year = calculatorPage.year;
    await expect(year).toHaveValue('');
    await expect(year).toHaveAttribute('placeholder', /Наприклад/);
  });

  test('no request without required fields, clear messages under the fields', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    await expectNoRequest(page, isCalc, () => calculatorPage.submitButton.click());
    await expect(calculatorPage.fieldError('auction_price_usd')).toHaveText('Вкажіть ціну аукціону ($).');
    await expect(calculatorPage.fieldError('engine_cc')).toHaveText("Оберіть об'єм двигуна.");
    await expect(calculatorPage.fieldError('vehicle_year')).toHaveText('Вкажіть рік випуску.');
    await expect(calculatorPage.price).toBeFocused();
  });

  test('electric: engine displacement is not required, battery is required', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    await calculatorPage.fuel.selectOption('electric');
    await calculatorPage.price.fill('10000');
    await calculatorPage.year.fill('2020');
    await expectNoRequest(page, isCalc, () => calculatorPage.submitButton.click());
    await expect(calculatorPage.fieldError('engine_cc')).toHaveCount(0);
    await expect(calculatorPage.fieldError('battery_capacity_kwh')).toHaveText('Вкажіть ємність батареї (кВт·год).');
  });

  test('port names in lists in Ukrainian (seed: Нью-Джерсі, Клайпеда)', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    await expect(page.getByLabel('Порт США').locator('option', { hasText: 'Нью-Джерсі' })).toHaveCount(1);
    await expect(page.getByLabel('Порт ЄС').locator('option', { hasText: 'Клайпеда' })).toHaveCount(1);
  });

  test('amounts in uk-UA format: space as thousands separator, no comma as thousands separator', async ({ page, calculatorPage }) => {
    await calculatorPage.goto();
    await calculatorPage.submit({ price: '12345' });
    const price = calculatorPage.row('Ціна аукціону').getByRole('cell').nth(1);
    await expect(price).toHaveText(/^\$12[   ]345$/);
    const total = page.getByTestId('calc-total-usd');
    await expect(total).toHaveText(/^\$\d{1,3}([   ]\d{3})+(,\d{1,2})?$/);
  });
});
