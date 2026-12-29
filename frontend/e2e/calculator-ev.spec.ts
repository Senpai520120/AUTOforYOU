/**
 * E2E: calculator — electric with battery capacity, hybrids with an engine, empty numeric fields are not
 * sent as 0 (task 2.5, 23-P17).
 */
import type { Page } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { CalculatorPage } from './pages/CalculatorPage';

test.use({ storageState: { cookies: [], origins: [] } });

const isCalc = CalculatorPage.isCalcRequest;

async function submitAndGetBody(page: Page, calculatorPage: CalculatorPage) {
  const reqPromise = page.waitForRequest(isCalc);
  const respPromise = page.waitForResponse((r) => isCalc(r.request()));
  await calculatorPage.submit();
  const req = await reqPromise;
  const resp = await respPromise;
  return { body: JSON.parse(req.postData() ?? '{}') as Record<string, unknown>, status: resp.status() };
}

test.beforeEach(async ({ calculatorPage }) => {
  await calculatorPage.goto();
});

test('success: «Електро» → battery field → 75 → excise is not 0, «Орієнтовний розрахунок»', async ({ page, calculatorPage }) => {
  await calculatorPage.fuel.selectOption('electric');
  const battery = calculatorPage.battery;
  await expect(battery).toBeVisible();
  await battery.fill('75');
  const { body, status } = await submitAndGetBody(page, calculatorPage);
  expect(status).toBe(201);
  expect(body.battery_capacity_kwh).toBe('75');
  await expect(page.getByText(/Акциз \((?!0\.00 EUR)[\d.]+ EUR\)/)).toBeVisible();
  await expect(calculatorPage.estimateNote).toContainText('Орієнтовний розрахунок');
  await expect(calculatorPage.estimateNote).toContainText('Ставки оновлено');
});

test('success: PHEV is calculated by the engine, without battery; the engine type goes into the request', async ({ page, calculatorPage }) => {
  await calculatorPage.fuel.selectOption('phev');
  await expect(calculatorPage.battery).toHaveCount(0);
  await calculatorPage.hybridEngine.selectOption('diesel');
  const { body, status } = await submitAndGetBody(page, calculatorPage);
  expect(status).toBe(201);
  expect(body.hybrid_engine).toBe('diesel');
  await expect(page.getByTestId('calc-vehicle')).toContainText('(дизельний двигун)');
});

test('error: «Електро» without battery — no request, field is invalid', async ({ page, calculatorPage }) => {
  await calculatorPage.fuel.selectOption('electric');
  const battery = calculatorPage.battery;
  await expectNoRequest(page, isCalc, () => calculatorPage.submitButton.click());
  expect(await battery.evaluate((el) => (el as HTMLInputElement).validity.valueMissing)).toBe(true);
});

test('petrol: no battery field, calculation as before, numbers are sent as numbers', async ({ page, calculatorPage }) => {
  await expect(calculatorPage.battery).toHaveCount(0);
  const { body, status } = await submitAndGetBody(page, calculatorPage);
  expect(status).toBe(201);
  expect(body.engine_cc).toBe(2000);
  expect(body.vehicle_year).toBe(2020);
  expect(body.battery_capacity_kwh).toBeUndefined();
  expect(body.hybrid_engine).toBeUndefined();
});

for (const field of ["Об'єм двигуна, л", 'Рік випуску']) {
  test(`помилка: порожнє поле «${field}» не відправляється як 0`, async ({ page, calculatorPage }) => {
    // The section with the price table has «Рік випуску» in its name too.
    const input = page.getByLabel(field).and(page.locator('input, select'));
    // Nothing is typed: both fields start empty.
    await expectNoRequest(page, isCalc, () => calculatorPage.submitButton.click());
    expect(await input.evaluate((el) => (el as HTMLInputElement).validity.valueMissing)).toBe(true);
    await expect(input).toHaveValue('');
  });
}
