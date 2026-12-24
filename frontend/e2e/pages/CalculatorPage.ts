import type { Locator, Page, Response } from '@playwright/test';
import { fillCalcForm } from '../helpers/calc-form';

/** /calculator: the form and its result. */
export class CalculatorPage {
  readonly price: Locator;
  readonly engineCc: Locator;
  readonly year: Locator;
  readonly fuel: Locator;
  readonly battery: Locator;
  readonly hybridEngine: Locator;
  readonly submitButton: Locator;
  readonly result: Locator;
  readonly error: Locator;
  readonly estimateNote: Locator;

  constructor(private readonly page: Page) {
    this.price = page.getByLabel('Ціна аукціону ($)', { exact: true });
    this.engineCc = page.getByLabel("Об'єм двигуна, л", { exact: true });
    this.year = page.getByLabel('Рік випуску', { exact: true });
    this.fuel = page.getByLabel('Тип палива');
    this.battery = page.getByLabel('Ємність батареї (кВт·год)');
    this.hybridEngine = page.getByLabel('Двигун гібрида');
    this.submitButton = page.getByRole('button', { name: 'Розрахувати' });
    this.result = page.getByTestId('calc-result');
    this.error = page.getByTestId('calc-error');
    this.estimateNote = page.getByTestId('calc-estimate-note');
  }

  /** For `expectNoRequest` and `waitForRequest`. */
  static isCalcRequest(r: { url(): string; method(): string }) {
    return r.url().includes('/api/v1/pricing/calculate/') && r.method() === 'POST';
  }

  async goto(query = '') {
    await this.page.goto(`/calculator${query}`);
  }

  /** Message under a field, by its name in the API. */
  fieldError(field: string) {
    return this.page.getByTestId(`error-${field}`);
  }

  /** Row of the cost table by its text. */
  row(text: string) {
    return this.page.getByRole('row').filter({ hasText: text });
  }

  /** Fills the empty required fields and submits; what the test has typed stays. */
  async submit(values?: Parameters<typeof fillCalcForm>[1]) {
    await fillCalcForm(this.page, values);
    await this.submitButton.click();
  }

  /** The same, and waits for the server's answer. */
  async calculate(): Promise<Response> {
    const response = this.page.waitForResponse((r) => CalculatorPage.isCalcRequest(r.request()));
    await this.submit();
    return response;
  }
}
