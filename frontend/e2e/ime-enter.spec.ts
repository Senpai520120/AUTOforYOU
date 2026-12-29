/**
 * E2E: Enter with which the IME confirms the typed word does not send a message (10.33). The API is mocked:
 * only the
 * behavior of the input field is needed.
 */
import type { Page, Request } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { expectNoRequest } from './helpers/network';

const CONVERSATION = /\/api\/v1\/messages\/conversations\/1\//;
const isSend = (r: Request) => r.method() === 'POST' && CONVERSATION.test(r.url());

async function openChat(page: Page) {
  await page.route(/\/api\/v1\/messages\/conversations\/(\?|$)/, (route) => route.fulfill({
    json: { count: 0, next: null, previous: null, results: [] },
  }));
  await page.route(CONVERSATION, (route) => route.fulfill({
    json: route.request().method() === 'POST'
      ? { id: 1, sender: 1, sender_name: 'Я', text: 'Привіт', created_at: '2026-01-01T00:00:00Z', read_at: null }
      : {
        id: 1, subject_title: 'Skoda', subject_url: '/ua', participants: [], messages: [], has_earlier: false,
        created_at: '2026-01-01T00:00:00Z', last_message_at: '2026-01-01T00:00:00Z',
        block: { can_block: false, blocked_by_me: false },
        photo_limits: { max_count: 5, max_size_mb: 5, max_total_mb: 18, allowed_types: ['image/jpeg'] },
      },
  }));
  await page.goto('/me/messages?conv=1');
  const box = page.getByRole('textbox', { name: 'Повідомлення' });
  await box.fill('Привіт');
  return box;
}

test.describe('Enter in correspondence', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('success: a regular Enter sends the message', async ({ page }) => {
    const box = await openChat(page);
    const sent = page.waitForRequest(isSend);
    await box.press('Enter');
    expect((await sent).postDataJSON()).toEqual({ text: 'Привіт' });
  });

  for (const [name, init] of [
    ['isComposing', { isComposing: true }], ['keyCode 229 (Safari)', { keyCode: 229 }],
  ] as const) {
    test(`обхід: Enter під час набору в IME нічого не надсилає — ${name}`, async ({ page }) => {
      const box = await openChat(page);
      await expectNoRequest(page, isSend, () => box.dispatchEvent('keydown', { key: 'Enter', bubbles: true, ...init }));
      await expect(box).toHaveValue('Привіт');
    });
  }
});
