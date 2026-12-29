/**
 * E2E: listing submission only with a confirmed phone (task 4.10).
 * E2E stack: C2C_ENABLED=true, submission open, PHONE_VERIFICATION_REQUIRED=true (default).
 * The bot is not configured on the e2e stack: issuing the link and the profile after "verify" are substituted
 * by page.route;
 * the real path through the bot (own/foreign contact) is checked by the Django tests
 * telegram_bot/tests_phone.py.
 * dealer - without a confirmed phone (not staff, so the step is shown), seller - with a confirmed one
 * (e2e_seed).
 */
import { test, expect, storageStatePath } from './fixtures';
import { catalogIds } from './helpers/catalog';
import { LISTING_SPECS } from './helpers/listing-form';

test.describe('Phone confirmation (4.10)', () => {

  test.describe('without confirmation', () => {
    test.use({ storageState: storageStatePath('dealer') });

    test('the submission form is closed with the step «Підтвердіть телефон»; after confirmation the form opens', async ({ page }) => {
      let verified = false;
      await page.route('**/api/v1/telegram/link-token/', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({ configured: true, link: 'https://t.me/afy_test_bot?start=link_x', bot_username: 'afy_test_bot' }),
      }));
      await page.route('**/api/v1/auth/profile/', async (route) => {
        if (route.request().method() !== 'GET' || !verified) return route.continue();
        const resp = await route.fetch();
        const body = await resp.json();
        return route.fulfill({ response: resp, json: { ...body, phone_verified: true, verified_phone: '+380670000099' } });
      });

      await page.goto('/local/new');
      await expect(page.getByRole('heading', { name: 'Підтвердіть телефон' })).toBeVisible();
      await expect(page.getByLabel('Марка')).toHaveCount(0);
      await page.getByRole('button', { name: 'Підтвердити через Telegram' }).click();
      await expect(page.getByRole('link', { name: 'Відкрити бота в Telegram' }))
        .toHaveAttribute('href', /^https:\/\/t\.me\/.+\?start=/);

      verified = true; // "the bot accepted the user's own contact"
      await page.getByRole('button', { name: /Я поділився контактом/ }).click();
      await expect(page.getByLabel('Марка')).toBeVisible();
    });

    test('bypass: without confirmation «перевірити» leaves the step, and a direct POST → 403 phone_not_verified', async ({ page, api }) => {
      await page.route('**/api/v1/telegram/link-token/', (route) => route.fulfill({
        status: 200, contentType: 'application/json',
        body: JSON.stringify({ configured: true, link: 'https://t.me/afy_test_bot?start=link_x', bot_username: 'afy_test_bot' }),
      }));
      await page.goto('/local/new');
      await page.getByRole('button', { name: 'Підтвердити через Telegram' }).click();
      await page.getByRole('button', { name: /Я поділився контактом/ }).click();
      await expect(page.getByRole('status').filter({ hasText: 'Телефон ще не підтверджено' })).toBeVisible();
      await expect(page.getByLabel('Марка')).toHaveCount(0);

      const dealer = await api('dealer');
      const cities = await (await dealer.get('/api/v1/local/cities/?q=вінниц')).json();
      const resp = await dealer.post('/api/v1/local/listings/', {
        data: {
          ...LISTING_SPECS, ...(await catalogIds(dealer, 'Skoda', 'Fabia')), year: 2015, mileage_km: 1, price: '1000', currency: 'USD',
          fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan', condition: 'used',
          region: cities[0].region, city: cities[0].id, description: '[E2E]', contact_phone: '+380501112295',
          agreed_to_rules: true, legal_confirmed: true,
        },
      });
      expect(resp.status()).toBe(403);
      expect((await resp.json()).code).toBe('phone_not_verified');
    });

    test('the step asks for the password when the server wants it', async ({ page }) => {
      await page.route('**/api/v1/telegram/link-token/', (route) => (
        route.request().postDataJSON()?.password
          ? route.fulfill({ json: { configured: true, link: 'https://t.me/afy_test_bot?start=link_x', bot_username: 'afy_test_bot' } })
          : route.fulfill({ status: 400, json: { password: ['Це поле обов\'язкове.'] } })
      ));
      await page.goto('/local/new');
      await page.getByRole('button', { name: 'Підтвердити через Telegram' }).click();
      await page.getByLabel('Пароль від акаунту').fill('any-password');
      await page.getByRole('button', { name: 'Продовжити' }).click();
      await expect(page.getByRole('link', { name: 'Відкрити бота в Telegram' })).toBeVisible();
    });

    test('the Telegram account shows «Телефон не підтверджено»', async ({ page }) => {
      await page.goto('/me/telegram');
      await expect(page.getByTestId('phone-status')).toContainText('Телефон не підтверджено');
    });
  });

  test.describe('with confirmation', () => {
    test.use({ storageState: storageStatePath('seller') });

    test('a seller with a confirmed phone sees the form and the status in the account right away', async ({ page }) => {
      await page.goto('/local/new');
      await expect(page.getByLabel('Марка')).toBeVisible();
      await expect(page.getByRole('heading', { name: 'Підтвердіть телефон' })).toHaveCount(0);
      await page.goto('/me/telegram');
      await expect(page.getByTestId('phone-status')).toContainText('Телефон підтверджено');
    });
  });
});
