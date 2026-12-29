/**
 * Feed of requests to all masters (task 9.70). The e2e stack runs with SERVICE_FEED_ENABLED=true; the master
 * is
 * the seeded "[E2E] Майстер" (seller@e2e.test), the client is buyer@e2e.test.
 */
import { test, expect, storageStatePath } from './fixtures';

const MASTER = '[E2E] Майстер';
const CATEGORY = 'avtoelektryk';
const CLIENT_PHONE = '+380671112233';
const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC', 'base64');

test.beforeEach(async ({ request }) => {
  const config = await (await request.get('/api/v1/site-settings/')).json();
  test.skip(!config.service_feed_enabled, 'SERVICE_FEED_ENABLED is off');
});

test('the client posts a request, the master names a price, the client chooses and confirms completion', async ({ browser }) => {
  const description = `[E2E] Гасне панель ${Date.now()}`;
  const client = await browser.newContext({ storageState: storageStatePath('buyer') });
  const master = await browser.newContext({ storageState: storageStatePath('seller') });
  const page = await client.newPage();
  // The seeded master's city: the feed shows the city of the profile by default.
  const cities = await (await page.request.get('/api/v1/services/cities/')).json() as
    { id: number; name: string; region: number; categories: string[] }[];
  const city = cities.find(c => c.categories.includes(CATEGORY))!;

  await page.goto('/services');
  await page.getByRole('link', { name: 'Опублікувати заявку для всіх майстрів' }).click();
  const form = page.getByTestId('open-request-form');
  await form.getByLabel('Послуга').selectOption({ label: 'Автоелектрик' });
  await form.getByLabel('Область').selectOption(String(city.region));
  await form.getByLabel('Пошук населеного пункту').fill(city.name);
  await form.getByRole('combobox', { name: 'Місто', exact: true }).selectOption(String(city.id));
  await form.getByLabel('Що потрібно зробити').fill(description);
  await form.getByRole('button', { name: 'Опублікувати заявку' }).click();
  const mine = page.getByTestId('open-request').filter({ hasText: description });
  await expect(mine).toContainText('Відгуків: 0');
  await mine.getByLabel('Додати фото (до 5)').setInputFiles({ name: 'problem.png', mimeType: 'image/png', buffer: PNG });
  await expect(mine.getByRole('img', { name: 'Фото 1' })).toBeVisible();

  const desk = await master.newPage();
  await desk.goto('/me/master-requests/feed');
  const item = desk.getByTestId('feed-item').filter({ hasText: description });
  await expect(item).not.toContainText(CLIENT_PHONE);
  await expect(item.getByRole('img', { name: 'Фото 1' })).toBeVisible();
  await item.getByRole('button', { name: 'Поскаржитися на заявку' }).click();
  await item.getByRole('button', { name: 'Надіслати скаргу' }).click();
  await expect(item.getByRole('status')).toHaveText('Скаргу надіслано.');
  await item.getByRole('button', { name: 'Відгукнутися' }).click();
  await item.getByLabel('Ваша ціна, грн').fill('900');
  await item.getByLabel('Коментар клієнту').fill('Подивлюсь сьогодні');
  await item.getByRole('button', { name: 'Надіслати відгук' }).click();
  await expect(item.getByTestId('my-offer')).toContainText('Чекає на рішення');

  await page.reload();
  const offer = mine.getByTestId('offer').filter({ hasText: MASTER });
  await expect(offer).toContainText('від 900 грн');
  await expect(mine).toContainText('Відгуків: 1');
  // One answer needs no sorting; the control appears from the second.
  await expect(mine.getByRole('combobox', { name: 'Сортувати відгуки' })).toHaveCount(0);
  await offer.getByRole('button', { name: 'Обрати майстра' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Ваш телефон').fill(CLIENT_PHONE);
  await dialog.getByRole('checkbox').check();
  await dialog.getByRole('button', { name: 'Підтвердити вибір' }).click();
  await expect(mine).toContainText('Майстра обрано');

  await desk.goto('/me/master-requests');
  const incoming = desk.getByTestId('service-request').filter({ hasText: description });
  await expect(incoming).toContainText(CLIENT_PHONE);
  await incoming.getByRole('button', { name: 'Виконано' }).click();
  await expect(incoming.getByTestId('request-status')).toHaveText('Виконана');

  await page.reload();
  const direct = page.getByTestId('service-request').filter({ hasText: description });
  await direct.getByRole('button', { name: 'Роботу виконано' }).click();
  await expect(direct.getByTestId('request-outcome')).toContainText('Роботу виконано');

  // The catalog is cached for a minute; a price limit no other test uses gives a page of its own.
  await page.goto(`/services/${CATEGORY}?max_price=987654`);
  await expect(page.getByTestId('pro-card').filter({ hasText: MASTER }).getByTestId('jobs-done'))
    .toContainText('Виконано робіт:');

  await client.close();
  await master.close();
});

test.describe('guest', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('the request page leads to login', async ({ page }) => {
    await page.goto('/services/request');
    await expect(page).toHaveURL(/\/login/);
    await expect(page.getByTestId('service-request-notice')).toContainText('опублікувати заявку для майстрів');
  });

  test('an empty result offers to post a request', async ({ page }) => {
    // No seeded master takes jobs for one hryvnia.
    await page.goto(`/services/${CATEGORY}?max_price=1`);
    await expect(page.getByText('Майстрів за цими умовами поки немає')).toBeVisible();
    await page.getByRole('link', { name: 'Опублікувати заявку', exact: true }).click();
    await expect(page).toHaveURL(/\/login/);
  });
});
