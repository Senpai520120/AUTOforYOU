/**
 * E2E: email change with double confirmation and session list (ROADMAP 9.15).
 *
 * Emails are intercepted by the Mailpit of the e2e stack (as in password.spec.ts). Each test registers its
 * own
 * user: ending sessions must not touch the shared storageState of the roles.
 */
import type { APIRequestContext, Browser, Page } from '@playwright/test';
import { test, expect, answerCookieBanner } from './fixtures';
import { registerViaApi } from './helpers/captcha';
import { e2ePassword } from './helpers/password';
import { LoginPage } from './pages/LoginPage';

test.use({ storageState: { cookies: [], origins: [] } });

const MAILPIT = process.env.MAILPIT_URL ?? 'http://localhost:8025';
const MAIL_TIMEOUT = 20_000;

const LETTER_SUBJECTS = {
  confirm: 'підтвердіть новий email',
  cancel: 'запит на зміну email',
  undo: 'email акаунту змінено',
};

async function emailChangeLink(request: APIRequestContext, to: string, action: keyof typeof LETTER_SUBJECTS) {
  let id = '';
  await expect.poll(async () => {
    const resp = await request.get(`${MAILPIT}/api/v1/search`, { params: { query: `to:"${to}" subject:"email"` } });
    const body = (await resp.json()) as { messages: { ID: string; Subject: string }[] };
    id = body.messages.find((m) => m.Subject.includes(LETTER_SUBJECTS[action]))?.ID ?? '';
    return id;
  }, { message: `лист (${action}) не надійшов у Mailpit`, timeout: MAIL_TIMEOUT }).not.toBe('');
  const message = (await (await request.get(`${MAILPIT}/api/v1/message/${id}`)).json()) as { Text: string };
  const match = message.Text.match(new RegExp(`(https?://\\S+/email-change/${action}\\?token=\\S+)`));
  expect(match, 'у листі немає посилання').not.toBeNull();
  const url = new URL(match![1]);
  return url.pathname + url.search;
}

async function uiLogin(page: Page, email: string, password: string) {
  const login = new LoginPage(page);
  await login.goto();
  await login.login(email, password);
  await expect(page).toHaveURL(/\/me$/);
}

async function secondDevice(browser: Browser) {
  const context = await browser.newContext({ storageState: { cookies: [], origins: [] } });
  await answerCookieBanner(context);
  return { context, page: await context.newPage() };
}

async function requestChange(page: Page, newEmail: string, password: string) {
  await page.goto('/me/security');
  const section = page.getByRole('region', { name: 'Зміна email' });
  await section.getByLabel('Новий email').fill(newEmail);
  await section.getByLabel('Пароль від акаунту').fill(password);
  await section.getByRole('button', { name: 'Змінити email' }).click();
  return section;
}

test.describe('Email change (9.15)', () => {
  test('success: request → link from the new address → login with the new address', async ({ page, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const password = e2ePassword();
    const newEmail = `new-${uniqueEmail}`;
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);

    const section = await requestChange(page, newEmail, password);
    await expect(section.getByRole('status')).toContainText('Ми надіслали лист на нову адресу');
    await expect(section.getByText(`Очікує підтвердження: ${newEmail}`)).toBeVisible();

    const link = await emailChangeLink(request, newEmail, 'confirm');
    await page.goto(link);
    await page.getByRole('button', { name: 'Підтвердити email' }).click();
    await expect(page.getByRole('status')).toHaveText('Email підтверджено.');

    await page.goto('/me/security');
    await expect(page.getByText(`Зараз: ${newEmail}`)).toBeVisible();
    // The link is single-use.
    await page.goto(link);
    await page.getByRole('button', { name: 'Підтвердити email' }).click();
    await expect(page.getByText('Посилання недійсне або термін його дії минув.')).toBeVisible();
  });

  test('bypass: after cancellation from the old address the confirmation does not work', async ({ page, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const password = e2ePassword();
    const newEmail = `new-${uniqueEmail}`;
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);
    await requestChange(page, newEmail, password);

    await page.goto(await emailChangeLink(request, uniqueEmail, 'cancel'));
    await page.getByRole('button', { name: 'Скасувати зміну' }).click();
    await expect(page.getByRole('status')).toContainText('Запит скасовано');

    await page.goto(await emailChangeLink(request, newEmail, 'confirm'));
    await page.getByRole('button', { name: 'Підтвердити email' }).click();
    await expect(page.getByText('Посилання недійсне або термін його дії минув.')).toBeVisible();
  });

  test('return: the link from the old address returns the account and leads to the new password', async ({ page, browser, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const password = e2ePassword();
    const newEmail = `new-${uniqueEmail}`;
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);
    await requestChange(page, newEmail, password);
    await page.goto(await emailChangeLink(request, newEmail, 'confirm'));
    await page.getByRole('button', { name: 'Підтвердити email' }).click();
    await expect(page.getByRole('status')).toHaveText('Email підтверджено.');

    // The owner of the old address is on another device without logging in.
    const owner = await secondDevice(browser);
    try {
      const link = await emailChangeLink(request, uniqueEmail, 'undo');
      await owner.page.goto(link);
      await owner.page.getByRole('button', { name: 'Повернути email' }).click();
      await expect(owner.page.getByRole('status')).toContainText('Email повернуто');
      await expect(owner.page.getByRole('link', { name: 'Задати новий пароль' })).toHaveAttribute('href', '/password-reset');
      // The link is single-use.
      await owner.page.goto(link);
      await owner.page.getByRole('button', { name: 'Повернути email' }).click();
      await expect(owner.page.getByText('Посилання недійсне або термін його дії минув.')).toBeVisible();
    } finally {
      await owner.context.close();
    }
    await page.goto('/me');
    await expect(page).toHaveURL(/\/login/);
  });

  test('error: wrong password', async ({ page, request, uniqueEmail }) => {
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    await uiLogin(page, uniqueEmail, password);
    const section = await requestChange(page, `new-${uniqueEmail}`, `${password}-wrong`);
    await expect(section.getByRole('alert')).toContainText('Невірний пароль.');
  });
});

test.describe('Sessions (9.15)', () => {
  test('another device is visible in the list, after ending it is logged out', async ({ page, browser, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    const second = await secondDevice(browser);
    try {
      await uiLogin(second.page, uniqueEmail, password);
      await uiLogin(page, uniqueEmail, password);
      await page.goto('/me/security');
      const section = page.getByRole('region', { name: 'Сесії' });
      await expect(section.getByRole('listitem')).toHaveCount(2);
      await expect(section.getByText('Цей пристрій')).toHaveCount(1);

      await section.getByRole('button', { name: /^Завершити сесію:/ }).click();
      await expect(section.getByRole('status')).toHaveText('Сесію завершено.');
      await expect(section.getByRole('listitem')).toHaveCount(1);
      await second.page.goto('/me');
      await expect(second.page).toHaveURL(/\/login/);
    } finally {
      await second.context.close();
    }
  });

  test('«Завершити всі інші сесії» keeps this device', async ({ page, browser, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const password = e2ePassword();
    await registerViaApi(request, uniqueEmail, password);
    const second = await secondDevice(browser);
    try {
      await uiLogin(second.page, uniqueEmail, password);
      await uiLogin(page, uniqueEmail, password);
      await page.goto('/me/security');
      const section = page.getByRole('region', { name: 'Сесії' });
      await section.getByRole('button', { name: 'Завершити всі інші сесії' }).click();
      await expect(section.getByRole('status')).toHaveText('Інші сесії завершено.');
      await expect(section.getByRole('listitem')).toHaveCount(1);
      await page.reload();
      await expect(page).toHaveURL(/\/me\/security$/);
      await second.page.goto('/me');
      await expect(second.page).toHaveURL(/\/login/);
    } finally {
      await second.context.close();
    }
  });
});
