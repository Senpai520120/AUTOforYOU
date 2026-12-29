/**
 * E2E: feedback form on /contacts (9.37). In the e2e stack a honeypot captcha applies (the button becomes
 * active after ~3 s).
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

test('guest: message sent, 204; /contact leads to /contacts', async ({ page }) => {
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

test('a second message in the same page session is accepted: the form takes a new token', async ({ page }) => {
  await page.goto('/contacts');
  for (const attempt of [1, 2]) {
    await fillForm(page);
    await page.getByTestId('feedback-form').getByLabel(/обробку персональних даних/).check();
    await expect(submitButton(page)).toBeEnabled();
    const [response] = await Promise.all([
      page.waitForResponse((r) => isSend(r.request())),
      submitButton(page).click(),
    ]);
    expect(response.status(), `message ${attempt}`).toBe(204);
    await page.getByTestId('feedback-sent').getByRole('button', { name: 'Написати ще' }).click();
  }
});

test('without consent the request is not sent', async ({ page }) => {
  await page.goto('/contacts');
  await fillForm(page);
  await expect(submitButton(page)).toBeEnabled();
  await expectNoRequest(page, isSend, () => submitButton(page).click());
  await expect(page.getByTestId('feedback-form')).toContainText('Потрібна згода на обробку персональних даних.');
});

test('a link to contacts is in the footer', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('contentinfo').getByRole('link', { name: 'Контакти' }).click();
  await expect(page.getByTestId('feedback-form')).toBeVisible();
});
