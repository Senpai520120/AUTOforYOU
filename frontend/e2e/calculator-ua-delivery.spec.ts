/**
 * E2E: delivery within Ukraine and broker services in the calculation (task 2.7, 09-Q5).
 * Data — demo rows of e2e_seed: «[E2E] Київ» $300, «[E2E] Ужгород» (price on request), «[E2E] Послуги
 * брокера» $500.
 */
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] } });

// 10.1: «РАЗОМ» now has cents, the separator depends on the locale (dot or comma) — we parse both.
// 10.17: uk-UA format — thousands separated by U+00A0 (or U+202F), decimal comma; everything except digits
// and .,
// is stripped below.
const money = (text: string) => {
  const t = text.replace(/[^\d.,]/g, '');
  const m = t.match(/^(.*?)[.,](\d{1,2})$/);
  return m ? Number(`${m[1].replace(/[.,]/g, '')}.${m[2]}`) : Number(t.replace(/[.,]/g, ''));
};

test('city selected — delivery and broker services with amounts, rate dates and tariffs; the total includes them', async ({ page, calculatorPage }) => {
  await calculatorPage.goto();
  const totalOf = async () => money(await calculatorPage.row('РАЗОМ').getByRole('cell').nth(1).innerText());

  const first = (await (await calculatorPage.calculate()).json()).breakdown;
  const withoutCity = await totalOf();

  await page.getByLabel('Доставка по Україні (місто)').selectOption({ label: '[E2E] Київ' });
  const resp = await calculatorPage.calculate();
  expect(resp.status()).toBe(201);
  const delivery = calculatorPage.row('Доставка по Україні');
  await expect(delivery).toContainText('$300');
  await expect(calculatorPage.row('[E2E] Послуги брокера')).toContainText('$500');
  await expect(calculatorPage.estimateNote).toContainText('Курс НБУ на');
  await expect(calculatorPage.estimateNote).toContainText('Тарифи на');
  // delivery within Ukraine (300) comes after customs clearance — the surcharge on it is exactly in USD,
  // without taxes
  const b = (await resp.json()).breakdown;
  expect(Number(b.total_usd_full) - Number(first.total_usd_full)).toBeCloseTo(Number(b.ua_delivery_usd), 2);
  expect(await totalOf()).toBeCloseTo(withoutCity + Number(b.ua_delivery_usd), 2);
  // 10.1: «РАЗОМ» in USD = breakdown.total_usd_full (with excise, VAT and pension fee), more than total_usd
  expect(Number(b.total_usd_full)).toBeGreaterThan(Number(b.total_usd));
  expect(await totalOf()).toBeCloseTo(Number(b.total_usd_full), 2);
});

test('no city — «уточнюється менеджером», the page does not crash', async ({ calculatorPage }) => {
  await calculatorPage.goto();
  const resp = await calculatorPage.calculate();
  const body = await resp.json();
  expect(body.breakdown.ua_delivery_pending).toBe(true);
  await expect(calculatorPage.row('Доставка по Україні')).toContainText('уточнюється менеджером');
});

test('city "price on request" — not included in the total', async ({ page, calculatorPage }) => {
  await calculatorPage.goto();
  await page.getByLabel('Доставка по Україні (місто)').selectOption({ label: '[E2E] Ужгород (ціна за запитом)' });
  await calculatorPage.calculate();
  await expect(calculatorPage.row('Доставка по Україні')).toContainText('уточнюється менеджером');
});

test('guest in /rates/ has no delivery and service amounts (Q11)', async ({ page }) => {
  const resp = await page.request.get('/api/v1/pricing/rates/');
  const raw = JSON.stringify({ a: (await resp.json()).ua_delivery_rates, b: (await resp.json()).broker_service_fees });
  expect(raw).toContain('[E2E] Київ');
  expect(raw).not.toContain('cost_usd');
  expect(raw).not.toContain('amount_usd');
});

test('substituted id (400) — message under the field, no raw JSON', async ({ page, calculatorPage }) => {
  await page.route('**/api/v1/pricing/calculate/', (r) =>
    r.fulfill({ status: 400, json: { ua_delivery_rate: ['Доставка до цього міста зараз недоступна. Оберіть інше.'] } }));
  await calculatorPage.goto();
  await calculatorPage.submit();
  await expect(calculatorPage.fieldError('ua_delivery_rate')).toHaveText('Доставка до цього міста зараз недоступна. Оберіть інше.');
  await expect(calculatorPage.error).not.toContainText('{');
});
