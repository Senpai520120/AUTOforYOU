/**
 * What a person has typed is not lost, an error is not hidden off the screen, and one press is one request.
 * The answers of the server are set by hand where the order of events matters.
 */
import path from 'path';
import type { Page, Route } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { fillContactPhone, fillSpecs } from './helpers/listing-form';

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
const page1 = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
const NOW = new Date().toISOString();
/** How often an open dialogue asks for new messages (app/me/messages/page.tsx). */
const POLL_MS = 15_000;

/** An answer that waits until the test lets it go. */
function gate() {
  let open = () => {};
  const opened = new Promise<void>((resolve) => { open = resolve; });
  return { opened, open: () => open() };
}

test.describe('lead under the calculation', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('a new calculation does not erase a started lead, and after a sent one the form opens again', async ({ page, calculatorPage }) => {
    const sent: { calculation_id: number }[] = [];
    await page.route('**/api/v1/leads/', (route) => {
      if (route.request().method() !== 'POST') return route.fallback();
      sent.push(route.request().postDataJSON());
      return json(route, { public_id: 'AFY-2026-1' }, 201);
    });
    await calculatorPage.goto();
    await calculatorPage.calculate();
    const form = page.getByTestId('lead-form');
    await form.getByLabel("Ім'я").fill('[E2E] Олена');
    await form.getByLabel('Телефон').fill('+380501112255');

    const recalculate = async (price: string) => {
      const response = page.waitForResponse((r) => r.url().endsWith('/pricing/calculate/'));
      await calculatorPage.price.fill(price);
      await calculatorPage.submitButton.click();
      const { calculation_id } = await (await response).json();
      await expect(calculatorPage.result).toContainText(`Розрахунок №${calculation_id}`);
      return calculation_id as number;
    };
    const second = await recalculate('9100');
    await expect(form.getByLabel("Ім'я")).toHaveValue('[E2E] Олена');

    await form.getByLabel(/обробку персональних даних/).check();
    await form.getByLabel(/передачу моїх контактних даних партнеру/).check();
    await form.getByRole('button', { name: 'Надіслати' }).click();
    await expect(page.getByTestId('lead-success')).toBeVisible();
    expect(sent.map((s) => s.calculation_id)).toEqual([second]);

    await recalculate('9200');
    await expect(form.getByLabel("Ім'я")).toBeVisible();
    await expect(page.getByTestId('lead-success')).toHaveCount(0);
  });

  test('lot catalog: leaving an unchanged field does not reset the page, «Назад» returns the search to the field', async ({ page, request }) => {
    const { lots_enabled } = await (await request.get('/api/v1/site-settings/')).json();
    test.skip(!lots_enabled, 'LOTS_ENABLED is off');
    await page.goto('/listings?search=BMW&page=1');
    const search = page.getByLabel('Пошук', { exact: true });
    await expect(search).toHaveValue('BMW');
    await search.focus();
    await search.blur();
    // Another search does change the address, so the one above had the time to.
    await search.fill('Audi');
    await search.press('Enter');
    await expect(page).toHaveURL(/search=Audi/);
    await expect(search).toBeFocused();
    await search.blur();
    await page.goBack();
    await expect(page).toHaveURL(/search=BMW&page=1/);
    await expect(search).toHaveValue('BMW');
  });
});

async function fillRequired(page: Page) {
  await page.goto('/local/new');
  await page.getByLabel('Марка').fill('Skoda');
  await page.getByLabel('Модель').fill('Fabia');
  await page.getByLabel('Рік').fill('2019');
  await page.getByLabel('Пробіг, км').fill('90000');
  await fillSpecs(page);
  await page.getByLabel('Ціна').fill('12000');
  await page.getByRole('combobox', { name: 'Населений пункт *' }).fill('Вінниц');
  await page.getByRole('option', { name: /^Вінниця/ }).click();
  await page.getByLabel('Опис').fill('[E2E] Опис');
  await fillContactPhone(page, '+380501112233');
  await page.getByRole('checkbox', { name: /правилами/ }).check();
  await page.getByRole('checkbox', { name: /не в розшуку/ }).check();
}

test.describe('listing form', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('without photos and when the server fails the focus goes to the message, after submission - to the heading', async ({ page }) => {
    let answer: { body: unknown; status: number } = { body: { detail: 'Ліміт оголошень вичерпано.' }, status: 400 };
    await page.route('**/api/v1/local/listings/', (route) => (
      route.request().method() === 'POST' ? json(route, answer.body, answer.status) : route.fallback()));
    await page.route('**/api/v1/local/listings/987654321/images/', (route) => json(route, [], 201));
    await fillRequired(page);
    const submit = page.getByRole('button', { name: 'Надіслати на модерацію' });
    await submit.click();
    const photoAlert = page.getByRole('alert').filter({ hasText: /фото/i });
    await expect(photoAlert).toBeFocused();
    await expect(photoAlert).toBeInViewport();

    await page.locator('input[type=file]').setInputFiles(path.join(__dirname, 'fixtures', 'car-1.jpg'));
    await expect(photoAlert).toHaveCount(0);
    await submit.click();
    const refusal = page.getByRole('alert').filter({ hasText: 'Ліміт оголошень вичерпано.' });
    await expect(refusal).toBeFocused();
    await expect(refusal).toBeInViewport();

    answer = { body: { id: 987654321 }, status: 201 };
    await submit.click();
    await expect(page.getByRole('heading', { name: 'Оголошення надіслано на модерацію' })).toBeFocused();
  });
});

test.describe('listing form: the phone is confirmed in the middle', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('selected photos stay after the confirmation screen', async ({ page }) => {
    await page.route('**/api/v1/local/listings/', (route) => (route.request().method() === 'POST'
      ? json(route, { code: 'phone_not_verified', detail: 'Підтвердьте телефон.' }, 403) : route.fallback()));
    await fillRequired(page);
    await page.locator('input[type=file]').setInputFiles(path.join(__dirname, 'fixtures', 'car-1.jpg'));
    const photo = page.getByRole('img', { name: 'Фото 1 з 1' });
    await expect(photo).toBeVisible();
    await page.getByRole('button', { name: 'Надіслати на модерацію' }).click();
    await expect(photo).toHaveCount(0);
    await page.route('**/api/v1/telegram/link-token/', (route) => json(route, { configured: true, link: 'https://t.me/e2e' }));
    await page.getByRole('button', { name: 'Підтвердити через Telegram' }).click();
    await page.getByRole('button', { name: 'Я поділився контактом — перевірити' }).click();
    await expect(photo).toBeVisible();
    await expect(page.getByLabel('Опис')).toHaveValue('[E2E] Опис');
  });
});

test.describe('master feed', () => {
  test.use({ storageState: storageStatePath('seller') });

  test('a review for one request does not erase a started review for another', async ({ page }) => {
    const item = (id: number, offer: unknown = null) => ({
      id, category: 1, category_name: `[E2E] Послуга ${id}`, city: 1, city_name: 'Київ', car_make: '', car_model: '',
      car_year: null, description: 'Опис', visit: 'any', budget_uah: null, status: 'open', photos: [], created_at: NOW,
      expires_at: NOW, offers_count: 0, my_offer: offer, reported: false,
    });
    let answered = false;
    await page.route('**/api/v1/services/feed/settings/', (route) => json(route, {
      notify_open_requests: false, city: 1, city_name: 'Київ', works_on_site: false, categories: ['x'] }));
    await page.route('**/api/v1/services/feed/?page=1', (route) => json(route, page1([
      item(1, answered ? { id: 5, status: 'active', price_uah: '900', price_type: 'from', text: 'Перший', created_at: NOW } : null),
      item(2)])));
    await page.route('**/api/v1/services/feed/1/offers/', (route) => { answered = true; return json(route, { id: 5 }, 201); });

    await page.goto('/me/master-requests/feed');
    const first = page.getByTestId('feed-item').filter({ hasText: '[E2E] Послуга 1' });
    const second = page.getByTestId('feed-item').filter({ hasText: '[E2E] Послуга 2' });
    await second.getByRole('button', { name: 'Відгукнутися' }).click();
    await second.getByLabel('Коментар клієнту').fill('Довгий текст');
    await first.getByRole('button', { name: 'Відгукнутися' }).click();
    await first.getByLabel('Ваша ціна, грн').fill('900');
    await first.getByLabel('Коментар клієнту').fill('Перший');
    await first.getByRole('button', { name: 'Надіслати відгук' }).click();
    await expect(first.getByTestId('my-offer')).toBeVisible();
    await expect(second.getByLabel('Коментар клієнту')).toHaveValue('Довгий текст');
  });
});

test.describe('messages', () => {
  test.use({ storageState: storageStatePath('buyer') });

  const message = (id: number, text = `Рядок ${id}`) => ({
    id, is_me: false, sender_name: 'Продавець', text, images: [], created_at: NOW, read_at: NOW });
  const SUBJECT = { kind: 'direct', subject_url: '' };

  async function openChat(page: Page, reply: (route: Route) => Promise<void>) {
    const ids = [901, 902];
    await page.route('**/api/v1/messages/conversations/?page=1', (route) => json(route, page1(ids.map((id) => ({
      ...SUBJECT, id, subject_title: `Діалог ${id}`, other_participant: { id: 1, display_name: `Людина ${id}`, role: 'user' },
      last_message_text: 'Рядок', last_message_at: NOW, unread_count: id === 902 ? 3 : 0 })))));
    for (const id of ids) {
      await page.route(new RegExp(`/api/v1/messages/conversations/${id}/(\\?.*)?$`), (route) => {
        if (route.request().method() === 'POST') return reply(route);
        const earlier = route.request().url().includes('before=');
        const from = earlier ? 1 : 41;
        return json(route, {
          ...SUBJECT, id, subject_title: `Діалог ${id}`, messages_left: null,
          participants: [{ id: 1, display_name: `Людина ${id}`, role: 'user', is_me: false }],
          messages: Array.from({ length: 40 }, (_, i) => message(from + i)),
          block: { can_block: false, blocked_by_me: false },
          photo_limits: { max_count: 5, max_size_mb: 5, max_total_mb: 20, allowed_types: ['image/png'] },
          has_earlier: !earlier, created_at: NOW, last_message_at: NOW });
      });
    }
    await page.goto('/me/messages?conv=901');
    await expect(page.getByText('Рядок 80', { exact: true })).toBeInViewport();
  }
  const field = (page: Page) => page.getByRole('textbox', { name: 'Повідомлення' });
  const send = (page: Page) => page.getByRole('button', { name: 'Надіслати', exact: true });

  test('text added during sending stays, the text of another dialog too', async ({ page }) => {
    let wait = gate();
    await openChat(page, async (route) => { await wait.opened; await json(route, message(500, 'Перше'), 201); });
    await field(page).fill('Перше');
    await send(page).click();
    await field(page).fill('Перше і друге');
    wait.open();
    await expect(page.getByText('Перше', { exact: true }).first()).toBeVisible();
    await expect(field(page)).toHaveValue('і друге');

    wait = gate();
    const answered = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().includes('/conversations/901/'));
    await send(page).click();
    await page.getByRole('button', { name: /Людина 902/ }).click();
    await expect(page.getByText('Рядок 80', { exact: true })).toBeVisible();
    await field(page).fill('Для іншої людини');
    wait.open();
    await answered;
    await expect(send(page)).toBeEnabled();
    await expect(field(page)).toHaveValue('Для іншої людини');
  });

  test('a message sent during background polling does not disappear', async ({ page }) => {
    await page.clock.install();
    await openChat(page, (route) => json(route,
      { ...message(500, 'Щойно надіслане'), is_me: true, created_at: new Date(Date.parse(NOW) + 60_000).toISOString() }, 201));
    const wait = gate();
    const polled = page.waitForRequest((r) => r.method() === 'GET' && r.url().includes('/conversations/901/'));
    await page.route(/\/conversations\/901\/(\?.*)?$/, async (route) => {
      if (route.request().method() === 'GET') await wait.opened;
      await route.fallback();
    });
    await page.clock.fastForward(POLL_MS);
    await polled;
    await field(page).fill('Щойно надіслане');
    await send(page).click();
    const sent = page.getByText('Щойно надіслане', { exact: true }).last();
    await expect(sent).toBeVisible();
    await expect(field(page)).toHaveValue('');
    const answered = page.waitForResponse((r) => r.request().method() === 'GET' && r.url().includes('/conversations/901/'));
    wait.open();
    await answered;
    await page.clock.runFor(1000);
    await expect(page.getByText('Рядок 80', { exact: true })).toBeVisible();
    // The message itself and the last words of the dialogue in the list.
    await expect(page.getByText('Щойно надіслане', { exact: true })).toHaveCount(2);
  });

  test('a refusal for a left dialog is named, not shown as an error of an open one', async ({ page }) => {
    const wait = gate();
    await openChat(page, async (route) => { await wait.opened; await json(route, { text: ['Не можна'] }, 400); });
    await field(page).fill('Текст');
    await send(page).click();
    await page.getByRole('button', { name: /Людина 902/ }).click();
    await expect(page.getByText('Рядок 80', { exact: true })).toBeVisible();
    wait.open();
    const alert = page.getByRole('alert').filter({ hasText: 'Не можна' });
    await expect(alert).toContainText('в попередньому діалозі не надіслано');
    await expect(field(page)).toHaveAttribute('aria-invalid', 'false');
    await alert.getByRole('button', { name: 'Закрити' }).click();
    await expect(alert).toHaveCount(0);
  });

  for (const [device, viewport] of [['комп’ютер', { width: 1280, height: 720 }], ['телефон', { width: 390, height: 740 }]] as const) {
    test(`відкритий діалог прокручує лише листування, а не сторінку: ${device}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await openChat(page, (route) => json(route, message(500, 'Нове'), 201));
      const scrolled = () => page.evaluate(() => window.scrollY);
      expect(await scrolled()).toBe(0);
      await page.goto('/me/messages');
      await page.getByRole('button', { name: /Людина 902/ }).click();
      // The warning comes later and takes a part of the message area: the last line must stay in view.
      await expect(page.getByTestId('scam-warning')).toBeVisible();
      await expect(page.getByText('Рядок 80', { exact: true })).toBeInViewport({ ratio: 1 });
      expect(await scrolled()).toBe(0);

      await field(page).fill('Нове');
      // Playwright scrolls the page to a button it clicks: do it before measuring, so only the site can move it later.
      await send(page).scrollIntoViewIfNeeded();
      const beforeSending = await scrolled();
      await send(page).click();
      await expect(page.getByRole('log', { name: 'Листування' }).getByText('Нове', { exact: true })).toBeInViewport();
      expect(await scrolled()).toBe(beforeSending);

      const earlier = page.getByRole('button', { name: 'Завантажити раніші' });
      await earlier.scrollIntoViewIfNeeded();
      const beforeLoading = await scrolled();
      await earlier.click();
      await expect(page.getByText('Рядок 41', { exact: true })).toBeInViewport();
      await expect(page.getByText('Рядок 1', { exact: true })).not.toBeInViewport();
      expect(await scrolled()).toBe(beforeLoading);
    });
  }

  test('earlier messages do not scroll the dialog down, unread ones are named by a word', async ({ page }) => {
    await openChat(page, (route) => json(route, {}, 500));
    await expect(page.getByRole('button', { name: /Людина 902 непрочитаних: 3/ })).toBeVisible();
    await page.getByRole('button', { name: 'Завантажити раніші' }).click();
    await expect(page.getByText('Рядок 1', { exact: true })).toBeAttached();
    // The scroll to the bottom is smooth: give it the time to happen.
    await page.waitForTimeout(1000);
    await expect(page.getByText('Рядок 80', { exact: true })).not.toBeInViewport();
  });

  test('an accidentally closed window «Написати продавцю» keeps the text; complaint and heart do not lose focus', async ({ page, api }) => {
    const mine = await (await (await api('seller')).get('/api/v1/local/my-listings/')).json();
    const { id } = (mine.results as { id: number; description: string }[])
      .find((l) => l.description.startsWith('[E2E] Skoda Octavia'))!;
    await page.goto(`/local/${id}`);
    const write = page.getByRole('button', { name: 'Написати продавцю' });
    await write.click();
    await page.getByLabel('Ваше перше повідомлення').fill('Довге питання');
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await write.click();
    await expect(page.getByLabel('Ваше перше повідомлення')).toHaveValue('Довге питання');
    await page.keyboard.press('Escape');

    await page.route('**/api/v1/reports/', (route) => json(route, { id: 1 }, 201));
    await page.getByRole('button', { name: 'Поскаржитися', exact: true }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Подати скаргу' }).click();
    await expect(page.getByText('Скаргу подано.')).toBeFocused();
    await page.keyboard.press('Escape');

    await page.route('**/api/v1/favorites/', (route) => (
      route.request().method() === 'POST' ? json(route, {}, 201) : route.fallback()));
    await page.route('**/api/v1/favorites/status/**', (route) => json(route, { is_favorite: false }));
    await page.reload();
    const add = page.getByRole('main').getByRole('button', { name: 'Додати в обране' });
    await add.focus();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('main').getByRole('button', { name: 'Прибрати з обраного' })).toBeFocused();
  });
});

test.describe('deletion', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('a double click deletes a search with one request, focus stays on the page', async ({ page }) => {
    const wait = gate();
    let deletes = 0;
    await page.route('**/api/v1/saved-searches/**', async (route) => {
      if (route.request().method() === 'DELETE') {
        deletes += 1;
        await wait.opened;
        return route.fulfill({ status: 204 });
      }
      return json(route, page1([{ id: 9001, kind: 'local', name: '[E2E] Зайвий', filters: {}, notify: true, email: false,
        frequency: 'daily', last_notified_at: null, created_at: NOW }]));
    });
    await page.goto('/me/saved-searches');
    await page.getByRole('button', { name: 'Видалити', exact: true }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Видалити пошук' }).dblclick();
    wait.open();
    await expect(page.getByText('[E2E] Зайвий')).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Збережені пошуки' })).toBeFocused();
    expect(deletes).toBe(1);
  });
});
