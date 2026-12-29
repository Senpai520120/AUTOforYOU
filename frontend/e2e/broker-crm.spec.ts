/**
 * E2E: the broker's working place (9.23): assignment, reminder, note, filters, a 390 px phone.
 * The request «[E2E] CRM брокера» comes from e2e_seed; no other spec touches it.
 */
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

const LEAD = '[E2E] CRM брокера';
const PHONE_VIEW = { width: 390, height: 844 };

const row = (page: Page) => page.getByTestId('broker-lead-item').filter({ hasText: LEAD });

/** Other specs leave many requests without a broker, so the list is searched, not read page by page. */
async function findLead(page: Page) {
  await page.goto('/broker/leads');
  await page.getByLabel('Ім’я, телефон або номер заявки').fill('CRM брокера');
  await page.getByRole('button', { name: 'Знайти' }).click();
}

async function openLead(page: Page) {
  await findLead(page);
  await row(page).getByRole('link').click();
  await expect(page.getByRole('heading', { name: /AFY-\d{4}-\d+/ })).toBeVisible();
}

const overflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

test.describe('Broker: working with a request @mobile', () => {
  test.use({ storageState: storageStatePath('broker'), viewport: PHONE_VIEW });

  test('take it, remind, write a note, find it in filters and unassign yourself', async ({ page }) => {
    await openLead(page);
    await page.getByRole('button', { name: 'Взяти в роботу' }).click();
    await expect(page.getByTestId('lead-assignments').getByRole('listitem')).not.toHaveCount(0);

    const reminder = page.getByRole('region', { name: 'Нагадування зателефонувати' });
    // Any time in the future will do.
    const tomorrow = new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
    await reminder.getByLabel('Дата й час (за Києвом)').fill(`${tomorrow}T10:30`);
    await reminder.getByRole('button', { name: /Нагадати|Перенести/ }).click();
    await expect(reminder.getByTestId('lead-reminder')).toContainText('10:30');

    const note = `[E2E] передзвонити після обіду ${Date.now()}`;
    await page.getByLabel('Нова нотатка (клієнт її не бачить)').fill(note);
    await page.getByRole('button', { name: 'Додати нотатку' }).click();
    await expect(page.getByTestId('lead-notes')).toContainText(note);
    expect(await overflow(page)).toBeLessThanOrEqual(0);

    await page.goto('/broker/leads');
    await page.getByRole('button', { name: 'Мої', exact: true }).click();
    await expect(row(page).getByTestId('lead-reminder-mark')).toContainText('10:30');
    expect(await overflow(page)).toBeLessThanOrEqual(0);

    await openLead(page);
    await reminder.getByRole('button', { name: 'Скасувати нагадування' }).click();
    await expect(reminder.getByText('Нагадування не поставлено.')).toBeVisible();
    await page.getByRole('button', { name: 'Зняти відповідального' }).click();
    await expect(page.getByText('Відповідальний: не призначено')).toBeVisible();

    await findLead(page);
    await expect(row(page)).toBeVisible();
    await page.getByRole('button', { name: 'Без відповідального' }).click();
    await expect(page).toHaveURL(/assigned_to=none/);
    await expect(row(page)).toBeVisible();
  });
});
