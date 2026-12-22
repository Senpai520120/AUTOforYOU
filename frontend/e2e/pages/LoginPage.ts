import { expect, type Locator, type Page, type Response } from '@playwright/test';
import { e2ePassword } from '../helpers/password';
import { HYDRATION } from '../helpers/timeouts';

/** /login: the email and password form. */
export class LoginPage {
  readonly email: Locator;
  readonly password: Locator;
  readonly submitButton: Locator;
  readonly wrongCredentials: Locator;

  constructor(private readonly page: Page) {
    this.email = page.locator('input[type="email"]');
    this.password = page.locator('input[type="password"]');
    this.submitButton = page.getByRole('button', { name: 'Увійти' });
    this.wrongCredentials = page.getByText('Невірний email або пароль');
  }

  async goto(next?: string) {
    await this.page.goto(next === undefined ? '/login' : `/login?next=${encodeURIComponent(next)}`);
  }

  /** Hydration can drop what is already typed, so it repeats until both fields keep their values. */
  async fill(email: string, password = e2ePassword()) {
    await expect(async () => {
      await this.email.fill(email);
      await this.password.fill(password);
      await expect(this.email).toHaveValue(email, HYDRATION);
      await expect(this.password).toHaveValue(password, HYDRATION);
    }).toPass();
  }

  /** Submits and returns the server's answer, for tests that check its status. */
  async submit(): Promise<Response> {
    const response = this.page.waitForResponse(
      (r) => new URL(r.url()).pathname === '/api/v1/auth/token/' && r.request().method() === 'POST',
    );
    await this.submitButton.click();
    return response;
  }

  /** The whole path for the form that is already open. */
  async login(email: string, password?: string) {
    await this.fill(email, password);
    return this.submit();
  }
}
