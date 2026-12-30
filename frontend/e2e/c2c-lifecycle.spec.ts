/**
 * E2E: listing lifecycle (task 4.3b; backend — 4.3a).
 *
 * Data — e2e_seed `_lifecycle_listings`: own listings "[E2E] Lifecycle <Model>" of a separate user
 * `lifecycle`;
 * each one is used by exactly one test (hide, renew, sold, delete...), so the shared data of other specs is
 * not
 * changed. The e2e stack is built anew on each run (scripts/e2e-cleanup.sh): a repeated run on the same stack
 * fails on changed records. The scenario "submitted → approved by moderator → in catalog" is not covered
 * here:
 * approval exists only in the Django admin (there is no moderator role in the e2e seeder).
 */
import type { APIRequestContext, Page } from '@playwright/test';
import { test, expect, storageStatePath, answerCookieBanner } from './fixtures';
import { expectNoRequest } from './helpers/network';

const GUEST = { cookies: [], origins: [] };
const isContactRequest = (r: { url(): string }) => /\/contact\//.test(r.url());

type Item = { id: number; model: string; status: string };

async function myItems(owner: APIRequestContext): Promise<Item[]> {
  const body = await (await owner.get('/api/v1/local/my-listings/')).json();
  return Array.isArray(body) ? body : body.results;
}

async function idOf(api: (role: 'lifecycle') => Promise<APIRequestContext>, model: string): Promise<number> {
  const found = (await myItems(await api('lifecycle'))).find((l) => l.model === model);
  if (!found) throw new Error(`e2e_seed: немає оголошення Lifecycle ${model}`);
  return found.id;
}

/** Lifecycle listing ids in the public catalog (anonymous). */
async function catalogIds(request: APIRequestContext, model: string): Promise<number[]> {
  const res = await request.get(`/api/v1/local/listings/?make=Lifecycle&model=${model}`);
  expect(res.status()).toBe(200);
  const body = await res.json();
  return (Array.isArray(body) ? body : body.results).map((l: { id: number }) => l.id);
}

/** Listing card in the cabinet. */
const card = (page: Page, model: string) =>
  page.locator('div.rounded-xl', { has: page.getByRole('link', { name: new RegExp(`Lifecycle ${model} `) }) });

test.describe('Listing lifecycle (4.3b)', () => {
  test.use({ storageState: storageStatePath('lifecycle') });

  test.beforeEach(async ({ request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
  });

  test('success: «Приховати» removes it from the catalog, «Показати знову» returns it', async ({ page, request, api }) => {
    const id = await idOf(api, 'LcHide');
    expect(await catalogIds(request, 'LcHide')).toContain(id);

    await page.goto('/me/local-listings');
    await card(page, 'LcHide').getByRole('button', { name: 'Приховати' }).click();
    await expect(card(page, 'LcHide').getByText('Приховане', { exact: true })).toBeVisible();
    await expect(card(page, 'LcHide').getByRole('button', { name: 'Приховати' })).toHaveCount(0);
    expect(await catalogIds(request, 'LcHide')).not.toContain(id);

    await card(page, 'LcHide').getByRole('button', { name: 'Показати знову' }).click();
    await expect(card(page, 'LcHide').getByText('Активне', { exact: true })).toBeVisible();
    expect(await catalogIds(request, 'LcHide')).toContain(id);
  });

  test('bypass: another user cannot hide someone else\'s listing (403)', async ({ api }) => {
    const id = await idOf(api, 'LcHide');
    const resp = await (await api('buyer')).patch(`/api/v1/local/listings/${id}/`, { data: { status: 'hidden' } });
    expect(resp.status()).toBe(403);
  });

  test('success: «Продовжити безкоштовно» for an expired listing without payment requests', async ({ page }) => {
    await page.goto('/me/local-listings');
    await page.getByRole('tab', { name: 'Архів' }).click();
    const row = card(page, 'LcRenew');
    await expect(row.getByText('Закінчилося', { exact: true })).toBeVisible();
    // The backend lets the owner edit and delete an expired ad, so the cabinet offers both.
    await expect(row.getByRole('link', { name: 'Редагувати' })).toBeVisible();
    await expect(row.getByRole('button', { name: 'Видалити' })).toBeVisible();
    await expectNoRequest(
      page,
      (r) => /\/(promote|payments)\//.test(r.url()),
      async () => {
        await row.getByRole('button', { name: /Продовжити безкоштовно/ }).click();
        await expect(row.getByText('Активне', { exact: true })).toBeVisible();
      },
    );
    await expect(row.getByRole('button', { name: /Продовжити/ })).toHaveCount(0);
  });

  test('bypass: renewing an active listing with a large balance → 400; RENEW is not in the tariffs', async ({ api, request }) => {
    const id = await idOf(api, 'LcSimilar');
    const resp = await (await api('lifecycle')).post(`/api/v1/local/listings/${id}/renew/`, { data: {} });
    expect(resp.status()).toBe(400);
    const tariffs = await request.get('/api/v1/local/tariffs/');
    expect(tariffs.status()).toBe(200);
    expect((await tariffs.json()).map((t: { type: string }) => t.type)).not.toContain('renew');
  });

  test('success: sale without a buyer from the site: poll → «Продано» page, no phone, «Пригнати схоже зі США» shown', async ({ page, request, api }) => {
    const id = await idOf(api, 'LcSoldPoll');
    await page.goto('/me/local-listings');
    await card(page, 'LcSoldPoll').getByRole('button', { name: 'Позначити проданим' }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByRole('button', { name: 'На AUTOforYOU' })).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'На іншому сайті' })).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'Знайомим / офлайн' })).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'Передумав продавати' })).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'Не хочу відповідати' })).toBeVisible();
    // A variant disabled in the admin (is_active=False) is not offered.
    await expect(dialog.getByRole('button', { name: /Вимкнений варіант/ })).toHaveCount(0);
    await dialog.getByRole('button', { name: 'Знайомим / офлайн' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'позначено як продане' })).toBeVisible();
    await expect(card(page, 'LcSoldPoll').getByText('Продано', { exact: true })).toBeVisible();

    await page.goto(`/local/${id}`);
    await expect(page.getByTestId('sold-banner')).toContainText('Продано');
    await expect(page.getByTestId('sold-calc-link')).toHaveText('Пригнати схоже зі США');
    await expect(page.getByTestId('sold-calc-link')).toHaveAttribute('href', /^\/calculator\?/);
    // Negative checks only after the positive markers above; no phone request is made on a sold page.
    await expectNoRequest(page, isContactRequest, async () => {
      await page.reload();
      await expect(page.getByTestId('sold-banner')).toBeVisible();
      await expect(page.getByRole('button', { name: 'Показати телефон' })).toHaveCount(0);
      await expect(page.getByRole('button', { name: 'Написати продавцю' })).toHaveCount(0);
    });
    // The contact of a sold listing is not given out even by a direct request.
    expect((await request.get(`/api/v1/local/listings/${id}/contact/`)).status()).toBe(404);
  });

  test('success: «Пропустити» in the poll also gives «Продано»', async ({ page }) => {
    await page.goto('/me/local-listings');
    await card(page, 'LcSoldSkip').getByRole('button', { name: 'Позначити проданим' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Пропустити' }).click();
    await expect(card(page, 'LcSoldSkip').getByText('Продано', { exact: true })).toBeVisible();
  });

  test('bypass: poll without status=sold or with a non-existent option → 400, listing stays active', async ({ api }) => {
    const id = await idOf(api, 'LcSoldOpts');
    const owner = await api('lifecycle');
    const options = await (await owner.get('/api/v1/local/sold-where-options/')).json();
    expect(options).toHaveLength(5);
    const noSold = await owner.patch(`/api/v1/local/listings/${id}/`, { data: { sold_where: options[0].id } });
    expect(noSold.status()).toBe(400);
    const missing = await owner.patch(`/api/v1/local/listings/${id}/`, { data: { status: 'sold', sold_where: 999999 } });
    expect(missing.status()).toBe(400);
    expect((await myItems(owner)).find((l) => l.id === id)?.status).toBe('active');
  });

  test('bypass: blocked by moderator — badge with reason, no «Показати знову»/«Продовжити»; renew and PATCH → 403', async ({ page, api, browser }) => {
    const id = await idOf(api, 'LcBlocked');
    await page.goto('/me/local-listings');
    const row = card(page, 'LcBlocked');
    await expect(row.getByTestId('blocked-notice')).toContainText('Заблоковано модератором');
    await expect(row.getByTestId('blocked-notice')).toContainText('[E2E] Підозра на шахрайство');
    for (const name of [/Показати знову/, /Продовжити/, /Редагувати/, /Видалити/, /Приховати/]) {
      await expect(row.getByRole('button', { name })).toHaveCount(0);
    }
    await expect(row.getByRole('link', { name: /Редагувати/ })).toHaveCount(0);

    const owner = await api('lifecycle');
    expect((await owner.post(`/api/v1/local/listings/${id}/renew/`, { data: {} })).status()).toBe(403);
    expect((await owner.patch(`/api/v1/local/listings/${id}/`, { data: { status: 'active' } })).status()).toBe(403);

    // The owner sees the badge on the page, the public gets 404.
    await page.goto(`/local/${id}`);
    await expect(page.getByTestId('status-notice')).toContainText('Заблоковано модератором');
    const guest = await browser.newContext({ storageState: GUEST });
    expect((await guest.request.get(`/local/${id}`)).status()).toBe(404);
    await guest.close();
  });

  test('success: deletion with confirmation — disappears from the cabinet and catalog, the buyer\'s deal stays', async ({ page, request, api, browser }) => {
    const id = await idOf(api, 'LcDelete');
    await page.goto('/me/local-listings');
    await card(page, 'LcDelete').getByRole('button', { name: 'Видалити' }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toContainText('Історія угод і відгуків збережеться');
    await dialog.getByRole('button', { name: 'Скасувати' }).click();
    await expect(card(page, 'LcDelete')).toBeVisible();

    await card(page, 'LcDelete').getByRole('button', { name: 'Видалити' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Видалити' }).click();
    await expect(card(page, 'LcDelete')).toHaveCount(0);
    expect(await catalogIds(request, 'LcDelete')).not.toContain(id);
    expect((await request.get(`/api/v1/local/listings/${id}/`)).status()).toBe(404);

    const buyerCtx = await browser.newContext({ storageState: storageStatePath('buyer') });
    const buyerPage = await buyerCtx.newPage();
    await answerCookieBanner(buyerPage);
    await buyerPage.goto('/me/deals');
    await expect(buyerPage.getByText(/Lifecycle LcDelete/).first()).toBeVisible();
    await buyerCtx.close();
  });

  test('success: owner sees pending listing with a badge, no phone or complaint; no ТОП/«Підняти» in cabinet', async ({ page, api }) => {
    const id = await idOf(api, 'LcPending');
    await page.goto(`/local/${id}`);
    await expect(page.getByTestId('status-notice')).toContainText('На модерації');
    await expect(page).toHaveTitle(/Моє оголошення/);
    await expect(page.locator('meta[name="robots"][content*="noindex"]')).toHaveCount(1);
    await expectNoRequest(page, isContactRequest, async () => {
      await page.reload();
      await expect(page.getByTestId('status-notice')).toBeVisible();
      await expect(page.getByRole('button', { name: 'Показати телефон' })).toHaveCount(0);
      await expect(page.getByRole('button', { name: /Поскаржитися/ })).toHaveCount(0);
    });

    await page.goto('/me/local-listings');
    const row = card(page, 'LcPending');
    await expect(row.getByText('На модерації', { exact: true })).toBeVisible();
    await expect(row.getByRole('button', { name: /ТОП/ })).toHaveCount(0);
    await expect(row.getByRole('button', { name: /Підняти/ })).toHaveCount(0);
  });
});

test.describe('Someone else\'s pending listing and the «Продано» page (4.3b)', () => {
  test.beforeEach(async ({ request }) => {
    const flags = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!flags.c2c_enabled, 'C2C вимкнено на цьому стеку');
  });

  test.describe('buyer', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('bypass: direct URL of someone else\'s pending listing → 404, no listing data in the HTML', async ({ page, api }) => {
      const id = await idOf(api, 'LcPending');
      const resp = await page.request.get(`/local/${id}`);
      expect(resp.status()).toBe(404);
      const html = await resp.text();
      expect(html).not.toContain('LcPending');
      expect(html).not.toContain('+380671112299');
      // The 404 page makes no phone request either.
      await expectNoRequest(page, isContactRequest, async () => {
        await page.goto(`/local/${id}`);
        await expect(page.locator('body')).not.toContainText('LcPending');
      });
    });

    test('bypass: a logged-in stranger on hidden and blocked → 404', async ({ page, api }) => {
      for (const model of ['LcHidden', 'LcBlocked']) {
        const id = await idOf(api, model);
        const resp = await page.request.get(`/local/${id}`);
        expect(resp.status(), model).toBe(404);
        expect(await resp.text()).not.toContain(model);
      }
    });
  });

  test.describe('guest', () => {
    test.use({ storageState: GUEST });

    test('success: fresh «Продано» — in the index (no noindex), has a block of similar ones, no phone', async ({ page, api }) => {
      const id = await idOf(api, 'LcSoldFresh');
      await page.goto(`/local/${id}`);
      await expect(page.getByTestId('sold-banner')).toBeVisible();
      await expect(page.getByRole('heading', { name: 'Схожі оголошення' })).toBeVisible();
      await expect(page.getByTestId('similar-listings')).toBeVisible();
      await expect(page.getByTestId('sold-calc-link')).toBeVisible();
      await expectNoRequest(page, isContactRequest, async () => {
        await page.reload();
        await expect(page.getByTestId('sold-calc-link')).toBeVisible();
        await expect(page.getByRole('button', { name: /телефон/i })).toHaveCount(0);
        await expect(page.locator('meta[name="robots"][content*="noindex"]')).toHaveCount(0);
        await expect(page.locator('body')).not.toContainText('+380671112299');
      });
    });

    test('bypass: «Продано» after LOCAL_LISTING_SOLD_NOINDEX_DAYS — noindex', async ({ page, api }) => {
      const id = await idOf(api, 'LcSoldOld');
      await page.goto(`/local/${id}`);
      await expect(page.getByTestId('sold-banner')).toBeVisible();
      await expect(page.locator('meta[name="robots"][content*="noindex"]')).toHaveCount(1);
    });
  });
});
