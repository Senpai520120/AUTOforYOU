import type { Page } from '@playwright/test';

// 10.17: calculator fields are empty by default (only placeholder hints). Tests that calculate enter values
// themselves.
const DEFAULTS = { price: '10000', engineCc: '2000', year: '2020' };

/**
 * Fills empty required fields (price, engine volume, year); does not touch values that the test
 * entered or the query gave.
 */
export async function fillCalcForm(page: Page, values: Partial<typeof DEFAULTS> = {}) {
  const v = { ...DEFAULTS, ...values };
  const volume = page.getByLabel("Об'єм двигуна, л", { exact: true });
  if ((await volume.inputValue()) === '') await volume.selectOption(v.engineCc);
  const fields: [string, string][] = [
    ['Ціна аукціону ($)', v.price],
    ['Рік випуску', v.year],
  ];
  for (const [label, value] of fields) {
    const input = page.getByLabel(label, { exact: true });
    if ((await input.inputValue()) === '') await input.fill(value);
  }
}
