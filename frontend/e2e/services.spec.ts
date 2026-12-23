/**
 * Directory of masters (task 9.63). The e2e stack runs with SERVICES_ENABLED=true; e2e_seed creates the checked
 * master "[E2E] Майстер" (user seller@e2e.test).
 */
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

const MASTER = '[E2E] Майстер';
const PHONE = '+380670000010';

test.describe.configure({ mode: 'serial' });

test.describe('Майстри: гість', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('знаходить майстра в категорії; телефону на сторінці немає і гість його не запитує', async ({ page }) => {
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

test.describe('Майстри: заявка', () => {
  test('клієнт залишає заявку, майстер закриває її, клієнт залишає відгук', async ({ browser }) => {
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

test.describe('Майстри: профіль', () => {
  test.use({ storageState: storageStatePath('dealer') });

  test('чернетка зберігається по кроках, без обовʼязкових полів на модерацію не відправити', async ({ page }) => {
    await page.goto('/me/master');
    await page.getByRole('checkbox', { name: 'Малярні роботи' }).check();
    await page.getByRole('button', { name: 'Зберегти й далі' }).click();
    await page.getByRole('button', { name: '5. Перевірка' }).click();
    await expect(page.getByTestId('profile-preview')).toContainText('Малярні роботи');
    await expect(page.getByRole('button', { name: 'Надіслати на модерацію' })).toHaveCount(0);

    await page.reload();
    await expect(page.getByRole('checkbox', { name: 'Малярні роботи' })).toBeChecked();
    await expect(page.getByTestId('profile-status')).toContainText('Чернетка');
  });
});
