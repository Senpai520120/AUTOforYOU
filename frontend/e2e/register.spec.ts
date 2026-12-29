/**
 * E2E: registration - mandatory consent to the Terms and the Privacy Policy.
 */
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';

test.describe("Registration — consent to the terms", () => {

  test('the form contains the fields and the consent checkbox', async ({ page }) => {
    await page.goto('/register');
    await expect(page).toHaveTitle(/AUTOforYOU/);

    await expect(page.locator('input[type="email"]')).toBeVisible();
    await expect(page.getByLabel(/Погоджуюсь з/)).toBeVisible();
    await expect(page.getByLabel(/Погоджуюсь з/)).not.toBeChecked();
  });

  test('without consent the form is not submitted', async ({ page }, testInfo) => {
    await page.goto('/register');

    // Unique email: otherwise after the first run "email taken" also keeps the user on /register.
    await page.fill('input[type="email"]', `e2e-consent-${Date.now()}-${testInfo.workerIndex}@e2e.test`);
    await page.locator('input[type="password"]').first().fill('StrongPass123!');
    await page.locator('input[type="password"]').nth(1).fill('StrongPass123!');

    await page.getByLabel(/18 років/).check();
    const consent = page.getByLabel(/Погоджуюсь з/);
    const isRegisterPost = (r: { url(): string; method(): string }) =>
      r.url().includes('/auth/register/') && r.method() === 'POST';
    const submit = page.getByRole('button', { name: 'Зареєструватися' });
    const pageError = page.getByText(/Необхідно погодитися з Умовами/);

    // Protection 1: browser required. The submit is blocked, no request.
    await expectNoRequest(page, isRegisterPost, async () => {
      await submit.click();
    });
    expect(await consent.evaluate((el: HTMLInputElement) => el.validity.valueMissing)).toBe(true);
    await expect(page).toHaveURL(/\/register/);
    await expect(pageError).toHaveCount(0);

    // Protection 2: a check on the page itself. We remove required - the browser lets
    // the submit through, but the page must show an error and not send a request.
    await consent.evaluate((el: HTMLInputElement) => el.removeAttribute('required'));
    await expectNoRequest(page, isRegisterPost, async () => {
      await submit.click();
      await expect(pageError).toBeVisible();
    });
    await expect(page).toHaveURL(/\/register/);
  });

  test('the link «Умовами використання» opens the terms page', async ({ page, context }) => {
    await page.goto('/register');

    // Previously the test was called «open correct pages», but it did not navigate anywhere -
    // it checked only visibility. Besides, the locator a[href="/terms"] matched
    // two elements (consent text and footer) and failed on strict mode.
    const [popup] = await Promise.all([
      context.waitForEvent('page'),
      page.getByRole('link', { name: 'Умовами використання' }).click(),
    ]);

    await popup.waitForLoadState();
    await expect(popup).toHaveURL(/\/terms$/);
    await expect(popup.getByRole('heading', { name: 'Умови використання' })).toBeVisible();
  });

  test('the link «Політикою конфіденційності» opens the privacy policy page', async ({ page, context }) => {
    await page.goto('/register');

    const [popup] = await Promise.all([
      context.waitForEvent('page'),
      page.getByRole('link', { name: 'Політикою конфіденційності' }).click(),
    ]);

    await popup.waitForLoadState();
    await expect(popup).toHaveURL(/\/privacy$/);
    await expect(popup.getByRole('heading', { name: 'Політика конфіденційності' })).toBeVisible();
  });

  test('the footer contains links to the legal documents', async ({ page }) => {
    await page.goto('/');

    const footer = page.getByRole('contentinfo');
    await expect(footer.getByRole('link', { name: 'Умови використання' })).toBeVisible();
    await expect(footer.getByRole('link', { name: 'Правила розміщення' })).toBeVisible();
    await expect(footer.getByRole('link', { name: 'Конфіденційність' })).toBeVisible();
    await expect(footer.getByRole('link', { name: 'Cookie' })).toBeVisible();
  });
});

test.describe('Registration: server errors next to the fields (10.28)', () => {

  test('email taken (400 for the field) → text next to email, aria-invalid, focus on the field', async ({ page, uniqueEmail }) => {
    const message = 'Користувач з таким email вже існує.';
    await page.route('**/api/v1/auth/register/', route =>
      route.fulfill({ status: 400, json: { email: [message] } }));

    await page.goto('/register');
    const email = page.getByLabel('Email');
    await email.fill(uniqueEmail);
    await page.locator('input[type="password"]').first().fill('StrongPass123!');
    await page.locator('input[type="password"]').nth(1).fill('StrongPass123!');
    await page.getByLabel(/Погоджуюсь з/).check();
    await page.getByLabel(/18 років/).check();
    await page.getByRole('button', { name: 'Зареєструватися' }).click();

    await expect(page.getByText(message)).toBeVisible();
    await expect(email).toHaveAttribute('aria-invalid', 'true');
    await expect(email).toHaveAccessibleDescription(message);
    await expect(email).toBeFocused();
  });

  test('autocomplete, inputmode and 16px font in the registration and login fields', async ({ page }) => {
    await page.goto('/register');
    await expect(page.getByLabel("Ім'я")).toHaveAttribute('autocomplete', 'given-name');
    await expect(page.getByLabel('Email')).toHaveAttribute('autocomplete', 'email');
    await expect(page.getByLabel('Телефон')).toHaveAttribute('autocomplete', 'tel');
    await expect(page.getByLabel('Телефон')).toHaveAttribute('inputmode', 'tel');
    await expect(page.getByLabel('Пароль', { exact: true })).toHaveAttribute('autocomplete', 'new-password');
    const size = await page.getByLabel('Email').evaluate(el => parseFloat(getComputedStyle(el).fontSize));
    expect(size).toBeGreaterThanOrEqual(16);

    await page.goto('/login');
    await expect(page.getByLabel('Пароль', { exact: true })).toHaveAttribute('autocomplete', 'current-password');
  });
});
