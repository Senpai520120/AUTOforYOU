/**
 * 9.66: whole journeys of several roles and «Back» to the same place.
 *
 * Only the joins between the parts: the parts themselves are proven by c2c-*, broker, report-user, services and
 * service-feed specs. Setup that those specs already cover goes through the API. Accounts are e2e_seed ones; the ads
 * belong to lifecycle@e2e.test, so the cabinet and the limits of seller@e2e.test are not touched.
 */
import type { APIRequestContext, Browser, Locator, Page } from '@playwright/test';
import { test, expect, storageStatePath, answerCookieBanner, type Role } from './fixtures';
import { LoginPage } from './pages/LoginPage';
import { fillCalcForm } from './helpers/calc-form';
import { captchaToken } from './helpers/captcha';
import { catalogIds } from './helpers/catalog';
import { LISTING_SPECS } from './helpers/listing-form';
import {
  approveInAdmin, openAdmin, publishMasterInAdmin, rejectInAdmin, rejectMasterInAdmin,
} from './helpers/moderation';
import { addPhoto } from './helpers/priced-listing';
import { ONE_LOOK, PAGE_CACHE } from './helpers/timeouts';

const GUEST = { cookies: [], origins: [] };
const MASTER = '[E2E] Майстер';
const CATEGORY = 'avtoelektryk';
/** A short window, so that the card is reached only by scrolling. */
const SHORT_VIEWPORT_HEIGHT = 400;
/** Late images may move the restored list by a few lines; losing the place moves it by the whole offset. */
const SCROLL_TOLERANCE_PX = 50;
/** No other spec creates a Skoda Fabia of these years, so the notifications of this journey are told apart by it. */
const JOURNEY_YEAR = 1991;

async function openAs(browser: Browser, role: Role) {
  const context = await browser.newContext({ storageState: storageStatePath(role) });
  await answerCookieBanner(context);
  return { context, page: await context.newPage() };
}

type OwnListing = { id: number; description: string };

async function ownListingId(owner: APIRequestContext, description: string, tab = 'current'): Promise<number> {
  const body = await (await owner.get(`/api/v1/local/my-listings/?tab=${tab}`)).json();
  const items: OwnListing[] = Array.isArray(body) ? body : body.results;
  const found = items.find((l) => l.description.startsWith(description));
  if (!found) throw new Error(`e2e_seed: немає оголошення «${description}»`);
  return found.id;
}

/** The dialogue of the buyer about the seller's seeded ad; a second call returns the same one. */
async function writeAboutListing(buyer: APIRequestContext, listingId: number, text: string): Promise<number> {
  const response = await buyer.post('/api/v1/messages/start/', {
    data: { listing_type: 'local', listing_id: listingId, text },
  });
  expect(response.ok()).toBeTruthy();
  return (await response.json()).conversation_id;
}

test.describe('9.66: paths of several roles', () => {
  test.beforeEach(async ({ request }) => {
    const settings = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!(settings.c2c_enabled && settings.c2c_public_posting_enabled), 'Подача C2C закрита на цьому стеку');
  });

  test('a guest wants to write to the seller → logs in → returns to the same listing and writes', async ({
    browser, api,
  }) => {
    const id = await ownListingId(await api('seller'), '[E2E] Mazda CX-5');
    const text = `[E2E] Чи можна подивитися ${Date.now()}`;
    const context = await browser.newContext({ storageState: GUEST });
    await answerCookieBanner(context);
    const page = await context.newPage();

    await page.goto(`/local/${id}`);
    await page.waitForLoadState('networkidle'); // a click before hydration is lost
    await page.getByRole('button', { name: 'Написати продавцю' }).click();
    await expect(page).toHaveURL(`/login?next=${encodeURIComponent(`/local/${id}`)}`);
    await new LoginPage(page).login('dealer@e2e.test');
    await expect(page).toHaveURL(new RegExp(`/local/${id}$`));

    await page.getByRole('button', { name: 'Написати продавцю' }).click();
    await page.getByLabel('Ваше перше повідомлення').fill(text);
    await page.getByRole('button', { name: 'Надіслати', exact: true }).click();
    await expect(page).toHaveURL(/\/me\/messages\?conv=\d+/);
    const dialogue = new URL(page.url());

    const seller = await openAs(browser, 'seller');
    await seller.page.goto(dialogue.pathname + dialogue.search);
    await expect(seller.page.getByRole('log')).toContainText(text);
    await seller.context.close();
    await context.close();
  });

  test('sale with a return: rejected → reason → fixed → published → deal from notification → review', async ({
    browser, api,
  }, testInfo) => {
    test.slow(); // two admin sessions and three people in one journey
    const year = JOURNEY_YEAR + testInfo.retry;
    const title = `Skoda Fabia ${year}`;
    const reason = `[E2E] Ціна не відповідає опису ${Date.now()}`;
    const owner = await api('lifecycle');
    const [city] = await (await owner.get('/api/v1/local/cities/?q=вінниц')).json();
    const created = await owner.post('/api/v1/local/listings/', {
      data: {
        ...LISTING_SPECS, ...(await catalogIds(owner, 'Skoda', 'Fabia')), year, mileage_km: 150000, engine_cc: 1600,
        price: '9000', currency: 'USD', fuel_type: 'petrol', transmission: 'manual', body_type: 'sedan',
        condition: 'used', region: city.region, city: city.id, description: `[E2E] Шлях продажу ${Date.now()}`,
        contact_phone: '+380670000003', agreed_to_rules: true, legal_confirmed: true,
      },
    });
    expect(created.status()).toBe(201);
    const { id } = await created.json();
    await addPhoto(owner, id);

    await rejectInAdmin(browser, id, reason);

    // The seller learns why from the notification and resubmits from the page it leads to.
    const seller = await openAs(browser, 'lifecycle');
    await seller.page.goto('/me/notifications');
    await seller.page.getByRole('button', { name: new RegExp(`«${title}» відхилено`) }).click();
    await expect(seller.page).toHaveURL(new RegExp(`/local/${id}$`));
    await expect(seller.page.getByTestId('status-notice')).toContainText(reason);
    await seller.page.getByRole('link', { name: 'Редагувати', exact: true }).click();
    const price = seller.page.getByLabel('Ціна');
    await expect(price).toHaveValue(/^9000/);
    // Nothing is sent for an untouched form, and the page says why.
    await seller.page.getByRole('button', { name: 'Зберегти зміни' }).click();
    await expect(seller.page.getByRole('alert').filter({ hasText: 'Нічого не змінено' })).toContainText(reason);
    await price.fill('8400');
    await seller.page.getByRole('button', { name: 'Зберегти зміни' }).click();
    await expect(seller.page).toHaveURL(new RegExp(`/local/${id}$`));
    await expect(seller.page.getByTestId('status-notice')).toContainText('На модерації');

    await approveInAdmin(browser, id);

    const buyer = await api('buyer');
    await writeAboutListing(buyer, id, `[E2E] Беру ${title}`);
    const [interested] = await (await owner.get(`/api/v1/deals/listing-buyers/${id}/`)).json();
    const proposed = await owner.post('/api/v1/deals/', { data: { listing_id: id, buyer_id: interested.id } });
    expect(proposed.status()).toBe(201);

    // The buyer gets to the deal from the notification, not by knowing the address.
    const client = await openAs(browser, 'buyer');
    await client.page.goto('/me/notifications');
    await client.page.getByRole('button', { name: new RegExp(`Пропозиція угоди.*${title}`) }).click();
    await expect(client.page).toHaveURL(/\/me\/deals$/);
    const deal = client.page.locator('div.rounded-xl', { has: client.page.locator(`a[href="/local/${id}"]`) });
    await deal.getByRole('button', { name: 'Підтвердити угоду' }).click();
    await deal.getByRole('radio', { name: '5 з 5' }).click();
    await deal.getByRole('button', { name: 'Надіслати відгук' }).click();
    await expect(deal.getByText('Ваш відгук:')).toBeVisible();

    await seller.page.goto('/me/notifications');
    await expect(seller.page.getByRole('button', { name: new RegExp(`Угоду підтверджено.*${title}`) })).toBeVisible();
    await seller.context.close();
    await client.context.close();
  });

  test('complaint → moderator warns → both sides see the result, the complainant is not named', async ({
    browser, api,
  }) => {
    test.slow(); // an admin session and two cabinets
    // A pair of its own: report-user.spec.ts keeps open complaints of buyer and dealer about the seller.
    const dealerApi = await api('dealer');
    const dealerAdId = await ownListingId(dealerApi, '[E2E] Ford Focus');
    const { seller_id: dealerId } = await (await dealerApi.get(`/api/v1/local/listings/${dealerAdId}/`)).json();
    const reporterApi = await api('lifecycle');
    const reviewed = async () => {
      const { results } = await (await reporterApi.get('/api/v1/notifications/')).json();
      return results.filter((n: { title: string }) => n.title === 'Вашу скаргу розглянуто').length;
    };
    const before = await reviewed();
    const filed = await reporterApi.post('/api/v1/reports/users/', { data: { user: dealerId, reason: 'fraud' } });
    expect(filed.status()).toBe(201);

    const reason = `[E2E] Просить передоплату ${Date.now()}`;
    const moderator = await openAdmin(browser);
    await moderator.page.goto('/admin/reports/report/?q=dealer%40e2e.test&status__exact=new');
    await moderator.page.getByRole('row').filter({ hasText: 'lifecycle@e2e.test' }).getByRole('checkbox').check();
    await moderator.page.locator('select[name="action"]').selectOption('warn_reported_user');
    await moderator.page.locator('button[name="index"]').click();
    await moderator.page.getByLabel(/За що попередження/).fill(reason);
    await moderator.page.getByRole('button', { name: 'Підтвердити' }).click();
    await expect(moderator.page.getByText(/Попереджено користувачів: 1/)).toBeVisible();
    await moderator.close();

    const warned = await openAs(browser, 'dealer');
    await warned.page.goto('/me/notifications');
    const warning = warned.page.getByRole('button', { name: /Попередження від модератора/ }).filter({ hasText: reason });
    await expect(warning).toBeVisible();
    await expect(warned.page.getByRole('main')).not.toContainText('lifecycle');
    await warned.context.close();

    const reporter = await openAs(browser, 'lifecycle');
    await reporter.page.goto('/me/notifications');
    await expect(reporter.page.getByRole('button', { name: /Вашу скаргу розглянуто/ })).toHaveCount(before + 1);
    await expect(reporter.page.getByRole('main')).not.toContainText(reason);
    await reporter.context.close();
  });

  test('relocation: buyer leaves a request → broker takes it → buyer sees it via link', async ({
    browser,
  }) => {
    const name = `[E2E] Шлях заявки ${Date.now()}`;
    const client = await openAs(browser, 'buyer');
    await client.page.goto('/calculator');
    await client.page.waitForLoadState('networkidle'); // hydration would drop a value typed before it
    await fillCalcForm(client.page);
    await client.page.getByRole('button', { name: 'Розрахувати' }).click();
    const form = client.page.getByTestId('lead-form');
    await form.getByLabel("Ім'я").fill(name);
    await form.getByLabel('Телефон').fill('067 111 22 44');
    await form.getByLabel(/обробку персональних даних/).check();
    await form.getByLabel(/передачу моїх контактних даних партнеру/).check();
    await form.getByRole('button', { name: 'Надіслати' }).click();
    const success = client.page.getByTestId('lead-success');
    await expect(success).toContainText(/AFY-\d{4}-\d+/);
    const code = (await success.innerText()).match(/AFY-\d{4}-\d+/)![0];
    await success.getByRole('link', { name: 'Мої заявки на пригон' }).click();
    const mine = client.page.getByTestId('lead-item').filter({ hasText: code });
    await expect(mine.getByText('Нова', { exact: true })).toBeVisible();

    const broker = await openAs(browser, 'broker');
    await broker.page.goto('/broker/leads');
    await broker.page.waitForLoadState('networkidle');
    await broker.page.getByLabel('Ім’я, телефон або номер заявки').fill(name);
    await broker.page.getByRole('button', { name: 'Знайти' }).click();
    await broker.page.getByTestId('broker-lead-item').filter({ hasText: code }).getByRole('link').click();
    await broker.page.getByRole('button', { name: 'Взяти в роботу' }).click();
    await expect(broker.page.getByTestId('lead-status')).toHaveText('У роботі');
    await broker.context.close();

    await client.page.reload();
    await expect(mine.getByText('У роботі', { exact: true })).toBeVisible();
    await client.context.close();
  });

  test('masters: the request from the feed after choosing and completing reaches the review on the master page', async ({
    browser, api, request,
  }) => {
    const settings = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!settings.service_feed_enabled, 'SERVICE_FEED_ENABLED is off');
    const description = `[E2E] Блимає фара ${Date.now()}`;
    const clientApi = await api('buyer');
    const masterApi = await api('seller');
    const categories: { id: number; slug: string }[] = await (await request.get('/api/v1/services/categories/')).json();
    const cities: { id: number; categories: string[] }[] = await (await request.get('/api/v1/services/cities/')).json();
    const published = await clientApi.post('/api/v1/services/open-requests/', {
      data: {
        category: categories.find((c) => c.slug === CATEGORY)!.id,
        city: cities.find((c) => c.categories.includes(CATEGORY))!.id,
        car_make: '', car_model: '', car_year: null, description, visit: 'any', budget_uah: null, lifetime_days: 1,
        website: '', captcha_token: await captchaToken(clientApi),
      },
    });
    expect(published.status()).toBe(201);
    const { id } = await published.json();
    const offered = await masterApi.post(`/api/v1/services/feed/${id}/offers/`, {
      data: { price_uah: '700', price_type: 'exact', text: '[E2E] Зроблю завтра' },
    });
    expect(offered.status()).toBe(201);
    const chosen = await clientApi.post(`/api/v1/services/open-requests/${id}/offers/${(await offered.json()).id}/choose/`, {
      data: { contact_phone: '+380671112233', agreed_to_share: true },
    });
    expect(chosen.status()).toBe(200);
    const { service_request: serviceRequest } = await chosen.json();
    const done = await masterApi.post(`/api/v1/services/requests/${serviceRequest}/status/`, {
      data: { status: 'done' },
    });
    expect(done.status()).toBe(200);

    const client = await openAs(browser, 'buyer');
    await client.page.goto('/me/service-requests');
    const row = client.page.getByTestId('service-request').filter({ hasText: description });
    const review = row.getByTestId('review-form');
    for (const label of ['Якість', 'Ввічливість', 'Пунктуальність']) await review.getByLabel(label).selectOption('5');
    await review.getByLabel('Відгук').fill(description);
    await review.getByRole('button', { name: 'Залишити відгук' }).click();
    await expect(row).toContainText('Ваш відгук: ★ 5');

    await row.getByRole('link', { name: MASTER }).click();
    await expect(client.page.getByTestId('pro-review').filter({ hasText: description })).toBeVisible();
    await client.context.close();
  });
});

test.describe('9.66: new master', () => {
  // A published master of another spec's account would change the catalog for the specs that follow.
  test.afterEach(async ({ api }) => {
    await (await api('lifecycle')).patch('/api/v1/services/me/profile/', { data: { services: [], city: null } });
  });

  test('form → rejected with reason → fixed → published → master found in the catalog', async ({
    browser, request,
  }) => {
    test.setTimeout(test.info().timeout + PAGE_CACHE.timeout); // the catalog may still show the list of a minute ago
    const settings = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!settings.services_enabled, 'SERVICES_ENABLED is off');
    const name = `[E2E] Новий майстер ${Date.now()}`;
    const reason = '[E2E] Опишіть, що саме ви фарбуєте';
    const description = '[E2E] Фарбую бампери та двері';
    const { context, page } = await openAs(browser, 'lifecycle');
    const next = page.getByRole('button', { name: 'Зберегти й далі' });
    const status = page.getByTestId('profile-status');

    await page.goto('/me/master');
    await page.getByRole('checkbox', { name: 'Малярні роботи' }).check();
    await next.click();
    await page.getByLabel('Область').selectOption({ index: 1 });
    const city = page.getByRole('combobox', { name: 'Місто', exact: true });
    await expect.poll(() => city.getByRole('option').count()).toBeGreaterThan(1);
    await city.selectOption({ index: 1 });
    await next.click();
    await page.getByLabel('Тип').selectOption({ label: 'Приватний майстер' });
    await page.getByLabel('Ім’я або назва').fill(name);
    await next.click();
    await page.getByRole('button', { name: '5. Перевірка' }).click();
    await page.getByRole('button', { name: 'Надіслати на модерацію' }).click();
    await expect(status).toHaveText('Профіль на модерації.');

    await rejectMasterInAdmin(browser, name, reason);
    await page.goto('/me/notifications');
    await page.getByRole('button', { name: /Профіль майстра: Відхилено/ }).filter({ hasText: reason }).first().click();
    await expect(page).toHaveURL(/\/me\/master$/);
    await expect(page.getByText(`Причина: ${reason}`)).toBeVisible();

    await page.getByRole('button', { name: '3. Про себе' }).click();
    await page.getByLabel(/^Про себе/).fill(description);
    await page.getByRole('button', { name: '5. Перевірка' }).click();
    await page.getByRole('button', { name: 'Надіслати на модерацію' }).click();
    await expect(status).toHaveText('Профіль на модерації.');

    await publishMasterInAdmin(browser, name);
    await page.goto('/services');
    await page.getByTestId('service-categories').getByRole('link', { name: 'Малярні роботи' }).click();
    const card = page.getByTestId('pro-card').filter({ hasText: name });
    await expect(page.getByRole('heading', { level: 1, name: 'Малярні роботи' })).toBeVisible();
    await expect(async () => {
      await page.reload();
      await expect(card).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await card.click();
    await expect(page.getByRole('heading', { level: 1, name })).toBeVisible();
    await expect(page.getByText(description)).toBeVisible();
    await context.close();
  });
});

const scrollY = (page: Page) => page.evaluate(() => window.scrollY);

/** Opens `list`, scrolls to `link`, follows it and goes back: the address, the card and the scroll must be the same. */
async function backReturnsToTheSamePlace(page: Page, list: string, link: Locator) {
  await page.setViewportSize({ width: page.viewportSize()!.width, height: SHORT_VIEWPORT_HEIGHT });
  await page.goto(list);
  await page.waitForLoadState('networkidle');
  await link.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  const place = await scrollY(page);
  expect(place).toBeGreaterThan(SCROLL_TOLERANCE_PX);

  await link.click();
  await expect(page).not.toHaveURL((url) => `${url.pathname}${url.search}` === list);
  await page.goBack();
  await expect(page).toHaveURL((url) => `${url.pathname}${url.search}` === list);
  await expect(link).toBeInViewport();
  await expect.poll(async () => Math.abs((await scrollY(page)) - place)).toBeLessThan(SCROLL_TOLERANCE_PX);
}

async function backFromMaster(page: Page) {
  const card = page.getByRole('article').filter({ hasText: MASTER });
  await backReturnsToTheSamePlace(page, `/services/${CATEGORY}?sort=new`,
    card.getByRole('link', { name: MASTER, exact: true }));
}

async function backFromOwnListing(page: Page, seller: APIRequestContext) {
  const id = await ownListingId(seller, '[E2E] Skoda Octavia', 'active');
  await backReturnsToTheSamePlace(page, '/me/local-listings?tab=active', page.locator(`a[href="/local/${id}"]`));
}

async function backFromAdToDialogue(page: Page, seller: APIRequestContext, buyer: APIRequestContext) {
  const id = await ownListingId(seller, '[E2E] Skoda Octavia', 'active');
  const text = `[E2E] Повернення ${Date.now()}`;
  const conversation = await writeAboutListing(buyer, id, text);
  await page.goto(`/me/messages?conv=${conversation}`);
  await page.getByRole('link', { name: /Переглянути оголошення/ }).click();
  await expect(page).toHaveURL(new RegExp(`/local/${id}$`));
  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`/me/messages\\?conv=${conversation}$`));
  await expect(page.getByRole('log')).toContainText(text);
}

test.describe('9.66: «Назад» from the master, the account and the dialog', () => {
  test.describe('from the list of masters', () => {
    test.use({ storageState: GUEST });

    test('the same order and place of the list', async ({ page }) => {
      await backFromMaster(page);
    });

    test('on phone: the same order and place of the list @mobile', async ({ page }) => {
      await backFromMaster(page);
    });
  });

  test.describe('from the listing to the seller account', () => {
    test.use({ storageState: storageStatePath('seller') });

    test('the same tab and place', async ({ page, api }) => {
      await backFromOwnListing(page, await api('seller'));
    });

    test('on phone: the same tab and place @mobile', async ({ page, api }) => {
      await backFromOwnListing(page, await api('seller'));
    });
  });

  test.describe('from the listing to the dialog', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('the same dialog', async ({ page, api }) => {
      await backFromAdToDialogue(page, await api('seller'), await api('buyer'));
    });

    test('on phone: the same dialog @mobile', async ({ page, api }) => {
      await backFromAdToDialogue(page, await api('seller'), await api('buyer'));
    });
  });
});
