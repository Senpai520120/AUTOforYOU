/**
 * E2E: repair estimate next to the «під ключ» total (9.60). Data: the e2e_seed row «[E2E] Передня частина»
 * $1200-$2500.
 */
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { CalculatorPage } from './pages/CalculatorPage';

test.use({ storageState: { cookies: [], origins: [] } });

test('damage type: the range is shown apart and the total stays the same', async ({ page, calculatorPage }) => {
  await calculatorPage.goto();
  const plain = (await (await calculatorPage.calculate()).json()).breakdown;
  await expect(page.getByTestId('calc-repair')).toHaveCount(0);
  const total = await page.getByTestId('calc-total-usd').innerText();

  await page.getByLabel('Ремонт: тип пошкодження').selectOption({ label: '[E2E] Передня частина' });
  const withRepair = (await (await calculatorPage.calculate()).json()).breakdown;

  expect(withRepair.total_usd_full).toBe(plain.total_usd_full);
  await expect(page.getByTestId('calc-repair')).toContainText('У суму «під ключ» не входить');
  await expect(page.getByTestId('calc-repair')).toContainText('[E2E] Передня частина');
  await expect(page.getByTestId('calc-total-usd')).toHaveText(total);
});

test('empty admin table: the own estimate is offered, damage types are not', async ({ page, calculatorPage }) => {
  await page.route('**/api/v1/pricing/rates/**', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), repair_cost_ranges: [] } });
  });
  await calculatorPage.goto();
  await expect(page.getByLabel('Ремонт: тип пошкодження')).toHaveCount(0);
  const choice = page.getByLabel('Ремонт', { exact: true });
  await expect(choice.getByRole('option')).toHaveText(['Не враховувати', 'Власна оцінка']);

  await choice.selectOption({ label: 'Власна оцінка' });
  await page.getByLabel('Ремонт від ($)').fill('100');
  await page.getByLabel('Ремонт до ($)').fill('900');
  await calculatorPage.calculate();

  await expect(page.getByTestId('calc-repair')).toContainText('Ваша оцінка. У суму «під ключ» не входить.');
});

test('own range upside down: a message under the field and no request', async ({ page, calculatorPage }) => {
  await calculatorPage.goto();
  await page.getByLabel('Ремонт: тип пошкодження').selectOption({ label: 'Власна оцінка' });
  await page.getByLabel('Ремонт від ($)').fill('900');
  await page.getByLabel('Ремонт до ($)').fill('100');

  await expectNoRequest(page, CalculatorPage.isCalcRequest, () => calculatorPage.submit());
  await expect(calculatorPage.fieldError('repair_max_usd')).toHaveText('Сума «до» не може бути меншою за суму «від».');
});
