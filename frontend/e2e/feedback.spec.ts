/**
 * E2E: форма звернення на /contacts (9.37). У e2e-стеку діє honeypot-капча (кнопка активна через ~3 с).
 */
import type { Page, Request } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';

test.use({ storageState: { cookies: [], origins: [] } });

const isSend = (r: Request) => r.url().endsWith('/api/v1/feedback/') && r.method() === 'POST';

async function fillForm(page: Page) {
  const form = page.getByTestId('feedback-form');
  await form.getByLabel(/Email або телефон/).fill('feedback@e2e.test');
  await form.getByLabel('Тема').selectOption({ label: 'Пригін авто' });
  await form.getByLabel('Повідомлення').fill('[E2E] Скільки коштує пригін?');
}

const submitButton = (page: Page) => page.getByTestId('feedback-form').getByRole('button', { name: 'Надіслати' });

test('гість: повідомлення надіслано, 204; /contact веде на /contacts', async ({ page }) => {
  await page.goto('/contact');
  await expect(page).toHaveURL(/\/contacts$/);
  await fillForm(page);
  await page.getByTestId('feedback-form').getByLabel(/обробку персональних даних/).check();
  const [response] = await Promise.all([
    page.waitForResponse((r) => isSend(r.request())),
    submitButton(page).click(),
  ]);
  expect(response.status()).toBe(204);
  await expect(page.getByTestId('feedback-sent')).toContainText('Повідомлення надіслано');
});

test('без згоди запит не надсилається', async ({ page }) => {
  await page.goto('/contacts');
  await fillForm(page);
  await expect(submitButton(page)).toBeEnabled();
  await expectNoRequest(page, isSend, () => submitButton(page).click());
  await expect(page.getByTestId('feedback-form')).toContainText('Потрібна згода на обробку персональних даних.');
});

test('посилання на контакти є в підвалі', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('contentinfo').getByRole('link', { name: 'Контакти' }).click();
  await expect(page.getByTestId('feedback-form')).toBeVisible();
});
