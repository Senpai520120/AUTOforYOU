/**
 * E2E: a failure of the server is not called a bad link, and a guest is told why the sign-in is shown.
 */
import { test, expect } from './fixtures';

const RETRY = 'Спробувати ще раз';

test('confirming an email: after a failure the same link works on the second try', async ({ page }) => {
  let calls = 0;
  await page.route('**/api/v1/auth/verify-email/', route => {
    calls += 1;
    return calls === 1
      ? route.fulfill({ status: 503, json: { detail: 'unavailable' } })
      : route.fulfill({ status: 200, json: {} });
  });
  await page.goto('/verify-email?uid=MQ&token=e2e');
  await expect(page.getByText('Посилання ще дійсне')).toBeVisible();
  await page.getByRole('button', { name: RETRY }).click();
  await expect(page.getByRole('heading', { name: 'Email підтверджено' })).toBeVisible();
  expect(calls).toBe(2);
});

test('confirming an email: a bad link has no retry', async ({ page }) => {
  await page.route('**/api/v1/auth/verify-email/', route => route.fulfill({ status: 400, json: { detail: 'bad' } }));
  await page.goto('/verify-email?uid=MQ&token=e2e');
  await expect(page.getByText('Посилання недійсне')).toBeVisible();
  await expect(page.getByRole('button', { name: RETRY })).toHaveCount(0);
});

test('unsubscribing: after a failure the page offers to try again', async ({ page }) => {
  await page.route('**/notifications/unsubscribe/**', route => route.fulfill({ status: 503, json: {} }));
  await page.goto('/unsubscribe/e2e-token');
  await expect(page.getByText('Посилання ще дійсне')).toBeVisible();
  await page.unroute('**/notifications/unsubscribe/**');
  await page.getByRole('button', { name: RETRY }).click();
  // The token is made up, so the server itself now answers that the link is bad.
  await expect(page.getByRole('button', { name: RETRY })).toHaveCount(0);
  await expect(page.getByText('Посилання ще дійсне')).toHaveCount(0);
});

test('@mobile a guest sent from an ad to the sign-in is told why', async ({ page }) => {
  await page.goto('/login?next=/local/1');
  await expect(page.getByTestId('listing-action-notice')).toContainText('написати продавцю');
  await page.goto('/login?next=/me');
  await expect(page.getByRole('heading', { name: 'Вхід' })).toBeVisible();
  await expect(page.getByTestId('listing-action-notice')).toHaveCount(0);
});
