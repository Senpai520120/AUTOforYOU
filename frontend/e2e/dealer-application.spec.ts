/**
 * E2E: where a dealer applicant stands (9.66). The section is off in the usual e2e stack, so these run only with
 * DEALERS_ENABLED=true; the decision itself and its notices are proven by users/tests.py and tests_dealer_notice.py.
 * The application is faked: a real one would stay in the buyer's account for the specs that follow.
 */
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

const REASON = 'Немає виписки з ЄДР';
const APPLICATION = {
  id: 1, company_name: 'ТОВ Тест', full_name: 'Тест Тестович', contact_phone: '+380670000002', documents: '',
  status: 'pending', review_notes: '', created_at: '2026-12-20T10:00:00Z', reviewed_at: null,
};

async function openWith(page: Page, application: Partial<typeof APPLICATION>) {
  await page.route('**/api/v1/dealers/application/', route => route.fulfill({ json: { ...APPLICATION, ...application } }));
  await page.goto('/dealers/apply');
}

test.describe('Dealer application', () => {
  test.beforeEach(async ({ request }) => {
    const settings = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!settings.dealers_enabled, 'DEALERS_ENABLED is off');
  });

  test.describe('applicant', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('a rejected application is visible with the reason, the form is filled in, after sending — «на розгляді»', async ({ page }) => {
      await openWith(page, { status: 'rejected', review_notes: REASON });
      await expect(page.getByText(`Причина: ${REASON}`)).toBeVisible();
      await expect(page.getByLabel('Назва компанії')).toHaveValue(APPLICATION.company_name);

      await page.route('**/api/v1/dealers/apply/', route => route.fulfill({ status: 201, json: APPLICATION }));
      await page.getByLabel(/Я даю згоду/).check();
      await page.getByLabel(/18 років/).check();
      await page.getByRole('button', { name: 'Подати заявку' }).click();
      await expect(page.getByText('Заявка на розгляді')).toBeVisible();
    });

    test('while the application is under review there is no form', async ({ page }) => {
      await openWith(page, {});
      await expect(page.getByText('Заявка на розгляді')).toBeVisible();
      await expect(page.getByRole('button', { name: 'Подати заявку' })).toHaveCount(0);
    });
  });

  test.describe('dealer', () => {
    test.use({ storageState: storageStatePath('dealer') });

    test('a verified dealer sees a link to their page instead of the form', async ({ page }) => {
      await openWith(page, { status: 'approved' });
      await expect(page.getByText('Ви вже перевірений дилер')).toBeVisible();
      await expect(page.getByRole('button', { name: 'Подати заявку' })).toHaveCount(0);
    });
  });
});
