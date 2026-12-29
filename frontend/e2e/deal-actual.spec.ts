/**
 * E2E: the actual costs of a delivered car against its calculation (9.52), on a 390 px phone.
 * The request «[E2E] Факт витрат» comes from e2e_seed; no other spec touches it.
 */
import { test, expect, storageStatePath } from './fixtures';

const LEAD = '[E2E] Факт витрат';
const PHONE_VIEW = { width: 390, height: 844 };
/** Every line of the seeded calculation; together $200 more than its $13 300. */
const FACT: Record<string, string> = {
  'Ціна на аукціоні': '8400', 'Аукціонні збори': '500', 'Доставка по США': '600', 'Морський фрахт': '1100',
  'Доставка з Європи в Україну': '300', 'Розмитнення та пенсійний збір': '2000', 'Доставка по Україні': '200',
  'Послуги': '400', 'Інше': '',
};

test.describe('Broker: actual costs @mobile', () => {
  test.use({ storageState: storageStatePath('broker'), viewport: PHONE_VIEW });

  test('enters amounts and sees the difference from the calculation', async ({ page }) => {
    await page.goto('/broker/leads');
    await page.getByLabel('Ім’я, телефон або номер заявки').fill('Факт витрат');
    await page.getByRole('button', { name: 'Знайти' }).click();
    await page.getByTestId('broker-lead-item').filter({ hasText: LEAD }).getByRole('link').click();

    // The calculation reads as the client saw it, not as field names.
    const calculation = page.getByTestId('calc-breakdown-scroll');
    await expect(calculation.getByRole('row', { name: /^Морський фрахт/ })).toContainText('1 300');
    await expect(calculation).not.toContainText(/_usd|NaN|undefined/);

    const block = page.getByRole('region', { name: 'Фактичні витрати' });
    for (const [label, value] of Object.entries(FACT)) {
      await block.getByLabel(`${label}, $`, { exact: true }).fill(value);
    }
    await block.getByRole('button', { name: 'Зберегти витрати' }).click();

    const table = block.getByTestId('deal-comparison');
    await expect(table.getByRole('row', { name: /^Морський фрахт/ })).toContainText('дешевше');
    await expect(table.getByRole('row', { name: /^Разом/ })).toContainText('дорожче');
    await expect(table.getByRole('row', { name: /^Разом/ })).toContainText('+1,5%');
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
