/**
 * 9.67: going back. Catalog with filters -> ad -> message to the seller -> dialogue, and Back twice.
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';

/** A short window, so that the card is reached only by scrolling. */
const SHORT_VIEWPORT_HEIGHT = 400;
/** Late images may move the restored list by a few lines; losing the place moves it by the whole offset. */
const SCROLL_TOLERANCE_PX = 50;

/** Longer than the pause between the parts of a streamed page. */
const SETTLE_MS = 700;

const CATALOG = '/ua?year_min=2018&year_max=2018&fuel_type=petrol&transmission=auto';

async function sellerActiveListingId(seller: APIRequestContext): Promise<number> {
  const body = await (await seller.get('/api/v1/local/my-listings/')).json();
  const items: { id: number; description: string }[] = Array.isArray(body) ? body : body.results;
  const found = items.find(l => l.description.startsWith('[E2E] Skoda Octavia'));
  if (!found) throw new Error('e2e_seed: немає active-оголошення продавця');
  return found.id;
}

const scrollY = (page: Page) => page.evaluate(() => window.scrollY);

/** The filters are streamed in above the cards and move them down, so the place counts once it stops changing. */
async function settledPlace(page: Page, card: Locator): Promise<number> {
  let place = -1;
  await expect(async () => {
    await card.evaluate(el => el.scrollIntoView({ block: 'center' }));
    const before = place;
    place = await scrollY(page);
    expect(place).toBe(before);
  }).toPass({ intervals: [SETTLE_MS] });
  return place;
}

async function backTwiceReturnsToTheSamePlace(page: Page, id: number) {
  await page.setViewportSize({ width: page.viewportSize()!.width, height: SHORT_VIEWPORT_HEIGHT });
  await page.goto(CATALOG);
  const card = page.locator(`a[data-card-link][href="/local/${id}"]`);
  const place = await settledPlace(page, card);
  expect(place).toBeGreaterThan(SCROLL_TOLERANCE_PX);

  await card.click();
  await page.getByRole('button', { name: 'Написати продавцю' }).click();
  await page.getByLabel('Ваше перше повідомлення').fill('[E2E] Чи актуально?');
  await page.getByRole('button', { name: 'Надіслати' }).click();
  await expect(page).toHaveURL(/\/me\/messages\?conv=\d+/);
  await expect(page.getByRole('link', { name: /Переглянути оголошення/ })).toHaveAttribute('href', `/local/${id}`);

  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`/local/${id}$`));
  await expect(page.getByRole('button', { name: 'Написати продавцю' })).toBeVisible();

  await page.goBack();
  await expect(page).toHaveURL(url => `${url.pathname}${url.search}` === CATALOG);
  await expect(card).toBeInViewport();
  await expect.poll(async () => Math.abs((await scrollY(page)) - place)).toBeLessThan(SCROLL_TOLERANCE_PX);
}

test.describe('9.67: back navigation', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test.beforeEach(async ({ request }) => {
    const s = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!(s.c2c_enabled && s.c2c_public_posting_enabled), 'Переписка відкрита лише в повному режимі C2C');
  });

  test('two "back" from the dialog: the listing, then the same place in the list with filters', async ({ page, api }) => {
    await backTwiceReturnsToTheSamePlace(page, await sellerActiveListingId(await api('seller')));
  });

  test('two "back" from the dialog on a phone @mobile', async ({ page, api }) => {
    await backTwiceReturnsToTheSamePlace(page, await sellerActiveListingId(await api('seller')));
  });

  test('dialog on a phone is a history step, "← Назад" does not make copies @mobile', async ({ page }) => {
    const list = /\/me\/messages$/;
    const back = page.getByRole('button', { name: '← Назад' });
    await page.goto('/ua');
    await page.goto('/me/messages');
    const conversation = page.getByRole('button', { name: /Користувач.*Skoda Octavia/ });

    await conversation.click();
    await expect(page).toHaveURL(/\/me\/messages\?conv=\d+/);
    const dialogue = page.url();
    await page.goBack();
    await expect(page).toHaveURL(list);
    await expect(conversation).toBeVisible();

    await conversation.click();
    await back.click();
    await expect(page).toHaveURL(list);
    await page.goBack();
    await expect(page).toHaveURL(/\/ua$/);

    // Came straight to the dialogue: the list takes its place in the history.
    await page.goto(dialogue);
    await back.click();
    await expect(page).toHaveURL(list);
    await page.goBack();
    await expect(page).toHaveURL(/\/ua$/);
  });
});
