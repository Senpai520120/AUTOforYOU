/**
 * E2E: e-mail unsubscribe of one saved search and the paused search in the cabinet (11.10).
 *
 * The token is made by `manage.py shell` in the backend container of the e2e stack (as in
 * unsubscribe-payments.spec.ts); without docker that scenario is skipped. The cabinet list is mocked:
 * it does not depend on which catalogues the stack has open.
 */
import { execFileSync } from 'child_process';
import type { Route } from '@playwright/test';
import { test, expect, storageStatePath } from './fixtures';
import { registerViaApi } from './helpers/captcha';
import { expectNoRequest } from './helpers/network';
import { e2ePassword } from './helpers/password';

function backendContainer(): string {
  const project = process.env.E2E_COMPOSE_PROJECT ?? 'autoforyou-e2e';
  try {
    return execFileSync('docker', [
      'ps', '-q',
      '--filter', `label=com.docker.compose.project=${project}`,
      '--filter', 'label=com.docker.compose.service=backend',
    ]).toString().trim().split('\n')[0];
  } catch {
    return '';
  }
}

/** Runs the code for the user `email` in `manage.py shell`; the value comes back as an `OUT=...` line. */
function backendShell(container: string, email: string, code: string): string {
  const out = execFileSync('docker', [
    'exec', '-e', `E2E_TARGET=${email}`, container, 'python', 'manage.py', 'shell', '-c',
    'import os; from django.contrib.auth import get_user_model; '
    + 'from saved_searches.models import SavedSearch; '
    + "user = get_user_model().objects.get_by_natural_key(os.environ['E2E_TARGET']); " + code,
  ]).toString();
  const line = out.split('\n').find((l) => l.startsWith('OUT='));
  if (!line) throw new Error('manage.py shell не повернув OUT=');
  return line.slice(4).trim();
}

test.describe('Unsubscribe from saved search emails', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('the page waits for the button, after it the emails are off, and the search remains', async ({ page, request, uniqueEmail }) => {
    test.setTimeout(120_000);
    const container = backendContainer();
    test.skip(!container, 'Немає docker/контейнера backend e2e-стека');
    await registerViaApi(request, uniqueEmail, e2ePassword());
    const token = backendShell(
      container, uniqueEmail,
      "s = SavedSearch.objects.create(user=user, name='[E2E] search', filters={}, email=True); "
      + 'from notifications.tokens import make_search_token; '
      + "print('OUT=' + make_search_token(s.pk, user.pk))",
    );
    const state = () => backendShell(
      container, uniqueEmail,
      "s = SavedSearch.objects.get(user=user); print(f'OUT={s.email},{s.notify}')",
    );

    await page.goto(`/unsubscribe/${token}`);
    const button = page.getByRole('button', { name: 'Відписатися', exact: true });
    await expect(button).toBeVisible();
    await expect(page).toHaveURL(/\/unsubscribe$/);
    expect(state()).toBe('True,True');

    await button.click();
    await expect(page.getByRole('heading', { name: /Ви відписалися від листів про/ })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Повернути підписку' })).toHaveCount(0);
    expect(state()).toBe('False,True');
  });
});

test.describe('Paused search in the account', () => {
  test.use({ storageState: storageStatePath('buyer') });

  test('«Відновити» turns the notifications on', async ({ page }) => {
    const search = {
      id: 1, kind: 'local', name: '[E2E] paused', filters: {}, notify: false, email: false,
      frequency: 'daily', last_notified_at: null, created_at: '2026-01-01T00:00:00Z',
    };
    const json = (route: Route, body: unknown) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
    await page.route(/\/api\/v1\/saved-searches\/(\?.*)?$/, (route) =>
      json(route, { count: 1, next: null, previous: null, results: [search] }));
    await page.route(/\/api\/v1\/saved-searches\/1\/$/, (route) => json(route, { ...search, notify: true }));

    await expectNoRequest(page, (r) => r.method() === 'PATCH', async () => {
      await page.goto('/me/saved-searches');
      await expect(page.getByText('Призупинено')).toBeVisible();
    });
    const patched = page.waitForRequest((r) => r.method() === 'PATCH');
    await page.getByRole('button', { name: 'Відновити' }).click();
    expect((await patched).postDataJSON()).toEqual({ notify: true });
    await expect(page.getByText('Призупинено')).toHaveCount(0);
  });
});
