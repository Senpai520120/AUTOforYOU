/**
 * Booking calendar (task 9.74). The e2e stack runs with SERVICE_BOOKING_ENABLED=true; the master is the
 * seeded
 * "[E2E] Майстер" (seller@e2e.test), the client is buyer@e2e.test and becomes eligible by opening the phone.
 */
import { test, expect, storageStatePath } from './fixtures';

const MASTER = '[E2E] Майстер';

test.beforeEach(async ({ request }) => {
  const config = await (await request.get('/api/v1/site-settings/')).json();
  test.skip(!config.service_booking_enabled, 'SERVICE_BOOKING_ENABLED is off');
});

test('the client proposes a free time, the master confirms', async ({ browser }) => {
  const client = await browser.newContext({ storageState: storageStatePath('buyer') });
  const master = await browser.newContext({ storageState: storageStatePath('seller') });
  const desk = await master.newPage();
  // A different minute on every run: slots of one master must not overlap, and the database is not always fresh.
  const day = new Date(Date.now() + (2 + Math.floor(Math.random() * 50)) * 24 * 60 * 60 * 1000);
  const startsAt = `${day.toISOString().slice(0, 10)}T11:00`;

  await desk.goto('/me/master-requests/calendar');
  const form = desk.getByTestId('slot-form');
  await form.getByLabel('Вільний час (за Києвом)').fill(startsAt);
  await form.getByRole('button', { name: 'Відкрити час' }).click();
  const date = startsAt.slice(0, 10).split('-').reverse().join('.');
  const slot = desk.getByTestId('slot').filter({ hasText: date });
  await expect(slot).toContainText('11:00');

  const page = await client.newPage();
  await page.goto('/services/avtoelektryk');
  await page.getByTestId('pro-card').filter({ hasText: MASTER }).click();
  await page.getByRole('button', { name: 'Показати телефон' }).click();
  await expect(page.getByTestId('pro-phone')).toBeVisible();
  await page.getByRole('button', { name: 'Показати вільний час' }).click();
  await page.getByRole('button', { name: date }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Запис надіслано' })).toBeVisible();

  await desk.reload();
  await slot.getByRole('button', { name: 'Підтвердити' }).click();
  await expect(slot).toContainText('Підтверджено');

  await page.goto('/me/service-requests');
  const booking = page.getByTestId('my-booking').filter({ hasText: date });
  await expect(booking).toContainText('Підтверджено');
  // Leave the calendar as it was.
  await booking.getByRole('button', { name: 'Скасувати запис' }).click();
  await page.getByRole('dialog', { name: 'Скасувати запис?' }).getByRole('button', { name: 'Скасувати запис' }).click();
  await expect(booking).toContainText('Скасовано клієнтом');
  await desk.reload();
  await slot.getByRole('button', { name: 'Прибрати' }).click();
  await expect(slot).toHaveCount(0);

  await client.close();
  await master.close();
});

test('a time reported as taken stops being a button', async ({ browser }) => {
  const client = await browser.newContext({ storageState: storageStatePath('buyer') });
  const page = await client.newPage();
  let taken = false;
  await page.route('**/booking/masters/*/slots/', (route) => route.fulfill({
    json: taken ? [] : [{ id: 1, starts_at: '2030-05-06T08:00:00Z', ends_at: '2030-05-06T09:00:00Z' }],
  }));
  await page.route('**/booking/slots/1/book/', (route) => {
    taken = true;
    return route.fulfill({ status: 400, json: { detail: ['Цей час уже зайнятий.'] } });
  });
  await page.goto('/services/avtoelektryk');
  await page.getByTestId('pro-card').filter({ hasText: MASTER }).click();
  await page.getByRole('button', { name: 'Показати вільний час' }).click();
  await page.getByRole('button', { name: '06.05.2030' }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'Цей час уже зайнятий.' })).toBeVisible();
  await expect(page.getByRole('button', { name: '06.05.2030' })).toHaveCount(0);
  await client.close();
});
