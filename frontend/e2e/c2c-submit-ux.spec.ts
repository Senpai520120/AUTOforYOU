/**
 * E2E: listing submission, UX (task 10.25; B4-B6, B10).
 * E2E stack: C2C enabled; seed: seller with a confirmed number, SiteSettings.listing_moderation_hours = 24.
 */
import type { Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { SEED_LISTING_PHONE, SELLER_VERIFIED_PHONE } from './helpers/listing-form';

const GUEST = { cookies: [], origins: [] };
const NOTICE = 'Щоб подати оголошення, увійдіть або зареєструйтесь. Реєстрація безкоштовна.';

test.describe('Explanation at login when next=/local/new', () => {
  test.use({ storageState: GUEST });

  for (const path of ['/login', '/register']) {
    test(`${path}?next=/local/new: пояснення видно, форма на місці`, async ({ page }) => {
      await page.goto(`${path}?next=/local/new`);
      await expect(page.getByText(NOTICE)).toBeVisible();
      await expect(page.getByLabel('Email')).toBeVisible();
    });

    test(`обхід: ${path} без next або з чужим next — пояснення немає`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByLabel('Email')).toBeVisible();
      await expect(page.getByText(NOTICE)).toHaveCount(0);
      await page.goto(`${path}?next=//evil.example`);
      await expect(page.getByLabel('Email')).toBeVisible();
      await expect(page.getByText(NOTICE)).toHaveCount(0);
    });
  }

  test('links between login and registration keep next', async ({ page }) => {
    await page.goto('/login?next=/local/new');
    // The header also has «Реєстрація» (without next) — we check the link in the main block.
    await expect(page.getByRole('main').getByRole('link', { name: 'Реєстрація' })).toHaveAttribute('href', /\/register\?next=%2Flocal%2Fnew/);
    await page.goto('/register?next=/local/new');
    await expect(page.getByRole('main').getByRole('link', { name: 'Увійти' })).toHaveAttribute('href', /\/login\?next=%2Flocal%2Fnew/);
  });
});

const TERM = 'Орієнтовний строк модерації — до 24 год.';

test('13.9: from home to /sell, moderation period from settings, the button leads to the form', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('main').getByRole('link', { name: /^Продати авто/ }).click();
  await expect(page).toHaveURL(/\/sell$/);
  await expect(page.getByTestId('sell-steps')).toContainText(TERM);
  await expect(page.getByTestId('sell-cta')).toHaveAttribute('href', '/local/new');
  expect(await (await page.request.get('/sitemap.xml')).text()).toContain('/sell<');
});

async function openForm(page: Page) {
  await page.goto('/local/new');
  await expect(page.getByLabel('Марка')).toBeVisible();
}

test.describe('/local/new form: button, period, phone', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('button «Надіслати на модерацію» and the period from settings', async ({ page }) => {
    await openForm(page);
    await expect(page.getByRole('button', { name: 'Надіслати на модерацію' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Опублікувати оголошення' })).toHaveCount(0);
    await expect(page.getByTestId('moderation-term')).toHaveText(TERM);
  });

  test('bypass: empty period in settings — no period line', async ({ page }) => {
    await page.route('**/api/v1/site-settings/', async (route) => {
      const res = await route.fetch();
      await route.fulfill({ response: res, json: { ...(await res.json()), listing_moderation_hours: null } });
    });
    const settings = page.waitForResponse((r) => r.url().endsWith('/api/v1/site-settings/'));
    await openForm(page);
    expect((await (await settings).json()).listing_moderation_hours).toBeNull();
    await expect(page.getByRole('button', { name: 'Надіслати на модерацію' })).toBeVisible();
    await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r(null)))));
    await expect(page.getByTestId('moderation-term')).toHaveCount(0);
  });

  test('confirmed seller: number filled in, hint about Telegram and /unlink', async ({ page }) => {
    await openForm(page);
    const phone = page.getByLabel('Контактний телефон');
    await expect(phone).toHaveValue('+380670000001');
    await expect(phone).not.toBeEditable();
    const hint = page.getByTestId('phone-hint');
    await expect(hint).toContainText('Номер з вашого підтвердженого Telegram');
    await expect(hint).toContainText('/unlink');
    await expect(hint.getByRole('link', { name: '«Telegram»' })).toHaveAttribute('href', '/me/telegram');
  });
});

test.describe('Card bottom panel: guest captcha @mobile', () => {
  test.use({ storageState: GUEST });

  test('«Подзвонити» when the captcha is not passed: scroll and focus on the check block @mobile', async ({ page, api }) => {
    const seller = await api('seller');
    const body = await (await seller.get('/api/v1/local/my-listings/')).json();
    const items: { id: number; description: string }[] = Array.isArray(body) ? body : body.results;
    const found = items.find((l) => l.description.startsWith('[E2E] Skoda Octavia (active)'));
    if (!found) throw new Error('e2e_seed: немає active-оголошення Skoda Octavia');
    await page.goto(`/local/${found.id}`);
    await page.getByRole('navigation', { name: 'Дії з оголошенням' }).getByRole('button', { name: /Подзвонити/ }).click();
    const box = page.getByTestId('guest-phone');
    await expect(box).toBeVisible();
    await expect(box).toBeFocused();
    await expect(box).toBeInViewport();
  });
});

test.describe('/sellers/[id]: no personal data', () => {
  test.use({ storageState: GUEST });

  test('seller page HTML has no phone and email', async ({ page, request }) => {
    const list = await (await request.get('/api/v1/local/listings/')).json();
    const detail = await (await request.get(`/api/v1/local/listings/${list.results[0].id}/`)).json();
    const res = await page.request.get(`/sellers/${detail.seller_id}`);
    expect(res.status()).toBe(200);
    const html = await res.text();
    expect(html).toContain('data-testid="seller-profile"');
    // The footer contains the site's public phone (SiteSettings, e2e_seed: +380500000000) — this is not the
    // seller's personal data.
    // So: the rendered <main> has no phone numbers at all, and the whole HTML has no seller numbers or email.
    // (SSR <main> contains only the loading stub — Next delivers the content in the stream after it.)
    await page.goto(`/sellers/${detail.seller_id}`);
    const main = page.getByRole('main');
    await expect(main.getByTestId('seller-profile')).toBeVisible();
    expect(await main.innerText()).not.toMatch(/\+?380\d{9}/);
    for (const secret of [SELLER_VERIFIED_PHONE, SELLER_VERIFIED_PHONE.slice(1), SEED_LISTING_PHONE,
      SEED_LISTING_PHONE.slice(1), 'seller@e2e.test', 'seller@']) {
      expect(html).not.toContain(secret);
    }
  });
});
