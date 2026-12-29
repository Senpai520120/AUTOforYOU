/**
 * E2E: legal pages and the footer show the details from site settings (task 1.12).
 * The settings are set by `manage.py e2e_seed` (E2E_SITE_SETTINGS).
 */
import { test, expect } from './fixtures';

const PAGES = ['/privacy', '/terms', '/refund', '/rules', '/cookies'] as const;

test.describe('legal pages with details', () => {
  for (const path of PAGES) {
    test(`${path}: реквізити, email, дата; плашки «Шаблон» немає`, async ({ page }) => {
      const resp = await page.goto(path);
      expect(resp?.status()).toBe(200);
      const main = page.locator('main');

      await expect(main.getByText('[E2E] Тестовий Власник').first()).toBeVisible();
      await expect(main.getByText('1234567890').first()).toBeVisible();
      await expect(main.getByText('Останнє оновлення: 01.10.2026')).toBeVisible();
      await expect(page.getByText('Шаблон — потребує перевірки юристом')).toHaveCount(0);
      await expect(main.getByText('Реквізити власника ще не заповнені')).toHaveCount(0);
      await expect(main.getByText(/заповнити|вписати|\[X\]/)).toHaveCount(0);
    });
  }

  test('privacy: email for requests, /me/data, ombudsman, partner without invented facts', async ({ page }) => {
    await page.goto('/privacy');
    const main = page.locator('main');

    await expect(main.getByRole('link', { name: 'privacy@e2e.test' })).toBeVisible();
    await expect(main.getByRole('link', { name: 'Мої дані' })).toHaveAttribute('href', '/me/data');
    await expect(main.getByText('Уповноваженого Верховної Ради України з прав людини')).toBeVisible();
    // partner_name is set in the seed (needed for leads, task 2.3): exactly this value is shown.
    await expect(page.getByTestId('privacy-partner')).toContainText('[E2E] Партнер');
    await expect(main.getByText(/переглянуті оголошення/i)).toHaveCount(0);
    await expect(main.getByText('Ім\'я й телефон клієнта в цю групу не передаються')).toBeVisible();
  });

  test('terms: contact email', async ({ page }) => {
    await page.goto('/terms');
    await expect(page.locator('main').getByRole('link', { name: 'support@e2e.test' })).toBeVisible();
  });

  test('footer: details, contacts, Telegram, 5 links and the partner disclaimer', async ({ page }) => {
    await page.goto('/terms');
    const footer = page.locator('footer');

    const requisites = footer.getByTestId('footer-requisites');
    await expect(requisites).toContainText('[E2E] Тестовий Власник');
    await expect(requisites).toContainText('1234567890');
    await expect(requisites).toContainText('support@e2e.test');
    await expect(requisites).toContainText('+380500000000');
    await expect(footer.getByTestId('footer-telegram-channel')).toHaveAttribute(
      'href',
      'https://t.me/e2e_channel',
    );
    for (const href of ['/terms', '/rules', '/refund', '/privacy', '/cookies']) {
      await expect(footer.locator(`a[href="${href}"]`)).toHaveCount(1);
    }
    // 10.8: the partner name from SiteSettings (partnerPhrase) is substituted into the disclaimer.
    await expect(footer.getByText(/Послугу пригону надає партнер( .+)?, а не AUTOforYOU/)).toBeVisible();
  });

  // Empty settings: the e2e seed fills them, and there is no way to change them from the browser
  // (the server-side fetch by Next is not intercepted by page.route; there is no admin API for settings).
  // The empty state is covered by the Django test site_settings/tests.py and by a manual check.
  test.fixme('empty settings: «Реквізити власника ще не заповнені адміністратором», «Шаблон» → 1.12 (needs e2e switch)', async () => {});
});
