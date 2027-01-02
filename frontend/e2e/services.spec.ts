/**
 * Directory of masters (task 9.63). The e2e stack runs with SERVICES_ENABLED=true; e2e_seed creates the
 * checked
 * master "[E2E] Майстер" (user seller@e2e.test).
 */
import { test, expect, answerCookieBanner, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

const MASTER = '[E2E] Майстер';
const PHONE = '+380670000010';

test.describe.configure({ mode: 'serial' });

test.describe('Masters: guest', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('finds a master in a category; there is no phone on the page and the guest does not ask for it', async ({ page }) => {
    await page.goto('/services');
    await page.getByTestId('service-categories').getByRole('link', { name: 'Автоелектрик' }).click();
    await page.getByTestId('pro-card').filter({ hasText: MASTER }).click();
    await expect(page.getByRole('heading', { level: 1, name: MASTER })).toBeVisible();
    expect(await page.content()).not.toContain(PHONE);

    await expectNoRequest(page, r => r.url().includes('/contact/'), async () => {
      await page.getByRole('button', { name: 'Показати телефон' }).click();
      await expect(page).toHaveURL(/\/login/);
    });
  });
});

test.describe('Masters: request', () => {
  test('the client leaves a request, the master closes it, the client leaves a review', async ({ browser }) => {
    const description = `[E2E] Не заводиться ${Date.now()}`;
    const client = await browser.newContext({ storageState: storageStatePath('buyer') });
    const master = await browser.newContext({ storageState: storageStatePath('seller') });

    const page = await client.newPage();
    await page.goto('/services/avtoelektryk');
    await page.getByTestId('pro-card').filter({ hasText: MASTER }).click();
    const form = page.getByTestId('service-request-form');
    await form.getByLabel('Що потрібно зробити').fill(description);
    await form.getByLabel('Ваш телефон').fill('+380671112233');
    await form.getByRole('checkbox').check();
    await form.getByRole('button', { name: 'Залишити заявку' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Заявку надіслано' })).toBeVisible();

    const desk = await master.newPage();
    await desk.goto('/me/master-requests');
    const incoming = desk.getByTestId('service-request').filter({ hasText: description });
    await incoming.getByRole('button', { name: 'Прийняти' }).click();
    await incoming.getByRole('button', { name: 'Виконано' }).click();
    await expect(incoming.getByTestId('request-status')).toHaveText('Виконана');

    await page.goto('/me/service-requests');
    await expect(page.getByTestId('service-request').filter({ hasText: description }).getByTestId('request-status'))
      .toHaveText('Виконана');

    const row = page.getByTestId('service-request').filter({ hasText: description });
    const review = row.getByTestId('review-form');
    for (const label of ['Якість', 'Ввічливість', 'Пунктуальність']) await review.getByLabel(label).selectOption('5');
    await review.getByLabel('Відгук').fill(description);
    await review.getByRole('button', { name: 'Залишити відгук' }).click();
    await expect(row).toContainText('Ваш відгук: ★ 5');

    await page.goto('/services/avtoelektryk');
    await page.getByTestId('pro-card').filter({ hasText: MASTER }).click();
    await expect(page.getByTestId('pro-review').filter({ hasText: description })).toBeVisible();

    await client.close();
    await master.close();
  });
});

test.describe('Masters: saved', () => {
  const category = '/services/avtoelektryk';

  test('a guest presses «Зберегти», logs in and returns to the same page', async ({ browser }) => {
    const guest = await browser.newContext({ storageState: { cookies: [], origins: [] } });
    await answerCookieBanner(guest);
    const page = await guest.newPage();
    await page.goto(`${category}?sort=new`);
    const card = page.getByRole('article').filter({ hasText: MASTER });
    await expectNoRequest(page, r => r.url().includes('/save/'), async () => {
      await card.getByRole('button', { name: 'Зберегти' }).click();
      await expect(page).toHaveURL(`/login?next=${encodeURIComponent(`${category}?sort=new`)}`);
    });
    await guest.close();
  });

  test('the client saves a master from the keyboard, sees it in the account and removes it', async ({ browser }) => {
    const client = await browser.newContext({ storageState: storageStatePath('buyer') });
    await answerCookieBanner(client);
    const page = await client.newPage();
    await page.setViewportSize({ width: 375, height: 800 });
    const state = page.waitForResponse(r => r.url().includes('/services/saved/status/'));
    await page.goto(category);
    const card = page.getByRole('article').filter({ hasText: MASTER });
    // A previous run may have left the master saved: the button is pressed only when the state has arrived.
    const button = card.getByRole('button', { name: /^(Зберегти|Збережено)$/ });
    await state;
    if (await button.getAttribute('aria-pressed') === 'true') await button.click();
    await expect(button).toHaveAttribute('aria-pressed', 'false');

    await button.focus();
    await page.keyboard.press('Enter');
    await expect(button).toHaveAttribute('aria-pressed', 'true');
    await expect(button).toHaveText('Збережено');
    await expect(card).toContainText(/Зберегли: \d+/);

    await card.getByRole('link', { name: MASTER }).click();
    await expect(page.getByRole('button', { name: 'Збережено' })).toHaveAttribute('aria-pressed', 'true');

    await page.goto('/me/masters');
    const row = page.getByRole('article').filter({ hasText: MASTER });
    await expect(row.getByRole('button', { name: 'Показати телефон' })).toBeVisible();
    await expect(row.getByRole('link', { name: 'Залишити заявку' })).toBeVisible();
    await row.getByRole('button', { name: 'Прибрати' }).click();
    await expect(row).toHaveCount(0);
    await client.close();
  });
});

test.describe('Masters: profile', () => {
  test.use({ storageState: storageStatePath('dealer') });

  test('a draft is saved step by step; without the required fields it cannot be sent for moderation', async ({ page }) => {
    await page.goto('/me/master');
    await page.getByRole('checkbox', { name: 'Малярні роботи' }).check();
    await page.getByRole('button', { name: 'Далі', exact: true }).click();
    await page.getByRole('button', { name: '4. Перевірка' }).click();
    await expect(page.getByTestId('profile-preview')).toContainText('Малярні роботи');
    await expect(page.getByRole('button', { name: 'Надіслати на перевірку' })).toHaveCount(0);

    await page.reload();
    await expect(page.getByRole('checkbox', { name: 'Малярні роботи' })).toBeChecked();
    await expect(page.getByTestId('profile-status')).toContainText('Чернетка');
  });
});

test.describe('Masters: work "before/after"', () => {
  test.use({ storageState: storageStatePath('dealer') });
  const PNG = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC', 'base64');

  test('the master adds a pair of photos with a description and deletes it', async ({ page }) => {
    const config = await (await page.request.get('/api/v1/site-settings/')).json();
    test.skip(!config.service_works_enabled, 'SERVICE_WORKS_ENABLED is off');
    const text = `[E2E] Відновили бампер ${Date.now()}`;

    await page.goto('/me/master');
    await page.getByRole('button', { name: '3. Про себе' }).click();
    // The photos are in the optional block of the step, closed while it is empty.
    const works = page.getByTestId('work-form');
    const extra = page.getByText('Додатково (можна пізніше)');
    await expect(extra).toBeVisible();
    if (!await works.isVisible()) await extra.click();
    const form = page.getByTestId('work-form');
    for (const label of ['Фото «до»', 'Фото «після»']) {
      await form.getByLabel(label).setInputFiles({ name: 'work.png', mimeType: 'image/png', buffer: PNG });
    }
    await form.getByLabel('Що зроблено (без телефонів і посилань)').fill(text);
    await form.getByRole('button', { name: 'Додати роботу' }).click();
    const card = page.getByTestId('work-card').filter({ hasText: text });
    await expect(card).toBeVisible();
    await card.getByRole('button', { name: 'Видалити' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByRole('button', { name: 'Скасувати' }).click();
    await expect(card).toBeVisible();
    await card.getByRole('button', { name: 'Видалити' }).click();
    await dialog.getByRole('button', { name: 'Видалити роботу', exact: true }).click();
    await expect(card).toHaveCount(0);
  });
});
