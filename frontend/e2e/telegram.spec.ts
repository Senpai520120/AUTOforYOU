/**
 * E2E: прив'язка Telegram на /me/telegram (задача 5.4, 23-P41).
 *
 * Бот у e2e-стеку не налаштований, тому «налаштований» стан емулюється через page.route на
 * POST /api/v1/telegram/link-token/. Фактичну прив'язку (/start link_...) і /unlink в боті
 * перевіряють Django-тести telegram_bot.
 */
import { test, expect, storageStatePath } from './fixtures';

const ME_URL = '**/api/v1/auth/profile/';
const LINK_TOKEN_URL = '**/api/v1/telegram/link-token/';

test.describe('Гість', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('обхід: гостя з /me/telegram перекидає на /login', async ({ page }) => {
    await page.goto('/me/telegram');
    await expect(page).toHaveURL(/\/login/);
  });
});

test.describe('Покупець без прив\'язки', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('успіх: посилання веде на бота з імені у відповіді API', async ({ page }) => {
    await page.route(LINK_TOKEN_URL, (route) => {
      expect(route.request().method()).toBe('POST');
      return route.fulfill({
        json: {
          configured: true,
          bot_username: 'e2e_demo_bot',
          token: '00000000-0000-0000-0000-000000000001',
          expires_at: new Date(Date.now() + 30 * 60000).toISOString(),
          link: 'https://t.me/e2e_demo_bot?start=link_00000000-0000-0000-0000-000000000001',
          note: 'x',
        },
      });
    });
    await page.goto('/me/telegram');
    await page.getByRole('button', { name: 'Прив\'язати Telegram' }).click();
    const link = page.getByRole('link', { name: /Відкрити @e2e_demo_bot у Telegram/ });
    await expect(link).toHaveAttribute('href', /^https:\/\/t\.me\/e2e_demo_bot\?start=link_/);
    await expect(page.getByText(/Посилання діє до \d{2}:\d{2}/)).toBeVisible();
  });

  test('помилка: бот не налаштований — повідомлення, посилання t.me немає', async ({ page }) => {
    await page.route(LINK_TOKEN_URL, (route) =>
      route.fulfill({
        json: { configured: false, bot_username: null, token: null, expires_at: null, link: null, note: null },
      }),
    );
    await page.goto('/me/telegram');
    await page.getByRole('button', { name: 'Прив\'язати Telegram' }).click();
    await expect(page.getByText('Telegram-бот ще не налаштований')).toBeVisible();
    // У футері є посилання на канал (t.me/e2e_channel із сиду) — перевіряємо саме посилання прив'язки.
    await expect(page.locator('a[href*="t.me/"][href*="start=link_"]')).toHaveCount(0);
  });

  test('помилка: 429 — зрозуміле повідомлення', async ({ page }) => {
    await page.route(LINK_TOKEN_URL, (route) =>
      route.fulfill({ status: 429, json: { detail: 'Request was throttled.' } }),
    );
    await page.goto('/me/telegram');
    await page.getByRole('button', { name: 'Прив\'язати Telegram' }).click();
    await expect(page.getByText('Забагато запитів')).toBeVisible();
  });

  test('the server asks for the password: its refusal is shown, the right password opens the link', async ({ page }) => {
    await page.route(LINK_TOKEN_URL, (route) => {
      const password = route.request().postDataJSON()?.password;
      if (password === 'right-password') {
        return route.fulfill({
          json: {
            configured: true, bot_username: 'e2e_demo_bot', token: 'x', expires_at: null, note: null,
            link: 'https://t.me/e2e_demo_bot?start=link_x',
          },
        });
      }
      const text = password === undefined ? 'Це поле обов\'язкове.' : 'Невірний пароль.';
      return route.fulfill({ status: 400, json: { password: [text] } });
    });
    await page.goto('/me/telegram');
    await page.getByRole('button', { name: 'Прив\'язати Telegram' }).click();
    const field = page.getByLabel('Пароль від акаунту');
    await expect(field).toHaveAttribute('autocomplete', 'current-password');
    await field.fill('wrong-password');
    await page.getByRole('button', { name: 'Продовжити' }).click();
    await expect(page.getByText('Невірний пароль.')).toBeVisible();
    await field.fill('right-password');
    await page.getByRole('button', { name: 'Продовжити' }).click();
    await expect(page.getByRole('link', { name: /Відкрити @e2e_demo_bot у Telegram/ })).toBeVisible();
    await expect(field).toHaveCount(0);
  });
});

test.describe('Покупець із прив\'язаним Telegram', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('P41-linked: відв\'язка просить пароль, з правильним Telegram відв\'язано', async ({ page }) => {
    let linked = true;
    await page.route(ME_URL, async (route) => {
      const response = await route.fetch();
      await route.fulfill({ response, json: { ...(await response.json()), telegram_id: linked ? 777 : null } });
    });
    await page.route('**/api/v1/telegram/link/', (route) => {
      if (route.request().postDataJSON()?.password !== 'right-password') {
        return route.fulfill({ status: 400, json: { password: ['Невірний пароль.'] } });
      }
      linked = false;
      return route.fulfill({ json: { ok: true } });
    });
    await page.goto('/me/telegram');
    await expect(page.getByText('Telegram прив\'язано')).toBeVisible();
    await page.getByRole('button', { name: 'Відв\'язати Telegram' }).click();
    const field = page.getByLabel('Пароль від акаунту');
    await field.fill('wrong-password');
    await page.getByRole('button', { name: 'Відв\'язати' }).click();
    await expect(page.getByText('Невірний пароль.')).toBeVisible();
    await field.fill('right-password');
    await page.getByRole('button', { name: 'Відв\'язати' }).click();
    await expect(page.getByText('Telegram ще не прив\'язаний до вашого акаунту.')).toBeVisible();
  });
});

test.describe('13.19: Telegram-блок на головній', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('є лише з іменем бота; клік шле telegram_click', async ({ page, request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    await page.goto('/');
    const block = page.getByTestId('home-telegram');
    await expect(block).toHaveCount(s.telegram_bot_username ? 1 : 0);
    if (!s.telegram_bot_username) return;
    await page.context().route('https://t.me/**', r => r.abort());
    const metric = page.waitForRequest(r => r.url().includes('/metrics/') && (r.postData() ?? '').includes('telegram_click'));
    await block.getByRole('link', { name: 'Відкрити бота' }).click();
    await metric;
  });
});
