/**
 * Direct dialogs without an ad (task 9.71). The e2e stack runs with DIRECT_MESSAGES_ENABLED=true; the master
 * is
 * the seeded "[E2E] Майстер" (seller@e2e.test). The client is a writer-*@e2e.test of its own for each
 * project and
 * retry: e2e_seed removes their dialogs, so the window of the first message appears in every run.
 */
import { test, expect, storageStatePath } from './fixtures';
import { e2ePassword } from './helpers/password';

const MASTER = '[E2E] Майстер';

test.use({ storageState: { cookies: [], origins: [] } });

test.beforeEach(async ({ request }) => {
  const config = await (await request.get('/api/v1/site-settings/')).json();
  test.skip(!config.direct_messages_enabled || !config.services_enabled, 'direct messages are off');
});

test('client writes to the master from the page, master replies, repeated «Написати» opens the same dialog @mobile',
  async ({ page, browser }, testInfo) => {
    const text = `[E2E] Чи працюєте в суботу ${Date.now()}`;
    await page.goto('/login');
    await page.waitForLoadState('networkidle'); // hydration would drop a value typed before it
    await page.locator('input[type="email"]').fill(`writer-${testInfo.project.name}-${testInfo.retry}@e2e.test`);
    await page.locator('input[type="password"]').fill(e2ePassword());
    await page.getByRole('button', { name: 'Увійти' }).click();
    await expect(page).toHaveURL(/\/me$/);

    await page.goto('/services/avtoelektryk');
    await page.getByRole('link', { name: MASTER, exact: true }).click();
    // The cards of the list have the same button, so the click must wait for the master's own page.
    await expect(page.getByRole('heading', { level: 1, name: MASTER })).toBeVisible();
    await page.getByRole('button', { name: 'Написати', exact: true }).click();
    await page.getByRole('textbox', { name: 'Ваше перше повідомлення' }).fill(text);
    await page.getByRole('button', { name: 'Надіслати', exact: true }).click();
    await expect(page).toHaveURL(/\/me\/messages\?conv=\d+/);
    await expect(page.getByRole('log')).toContainText(text);
    const conversation = new URL(page.url());

    const master = await browser.newContext({ storageState: storageStatePath('seller') });
    const desk = await master.newPage();
    await desk.goto(conversation.pathname + conversation.search);
    await desk.getByRole('textbox', { name: 'Повідомлення', exact: true }).fill('[E2E] Так, до 15:00');
    await desk.getByRole('button', { name: 'Надіслати', exact: true }).click();
    await expect(desk.getByRole('log')).toContainText('до 15:00');
    await master.close();

    await page.goBack();
    await page.getByRole('button', { name: 'Написати', exact: true }).click();
    await expect(page).toHaveURL(conversation.href);
    await expect(page.getByRole('log')).toContainText('до 15:00');
  });
