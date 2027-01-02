/**
 * E2E: unsubscribe with one link and payment history (task 4.9).
 *
 * The unsubscribe token is taken without a public endpoint: `manage.py shell` in the backend container of the
 * e2e stack
 * (as in account-hardening.spec.ts; the container is found by the label of the compose project
 * E2E_COMPOSE_PROJECT,
 * by default autoforyou-e2e). Without docker the unsubscribe scenarios are skipped. The token signature is
 * the same as in the letter.
 * Payments: rows `E2E-PAY-*` from `manage.py e2e_seed` (buyer: 4 statuses; seller: one foreign). The payments
 * UI is
 * skipped if payments are off (PAYMENTS_ENABLED=false): then «тимчасово недоступні» is checked.
 */
import { execFileSync } from 'child_process';
import { test, expect, storageStatePath } from './fixtures';
import { registerViaApi } from './helpers/captcha';
import { e2ePassword } from './helpers/password';

type Kind = 'listing_expiring' | 'saved_search';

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

/** Runs code in `manage.py shell` of the backend container; returns the value via the line `OUT=...`. */
function backendShell(container: string, email: string, code: string): string {
  const out = execFileSync('docker', [
    'exec', '-e', `E2E_TARGET=${email}`, container, 'python', 'manage.py', 'shell', '-c',
    'import os; from django.contrib.auth import get_user_model; '
    + "user = get_user_model().objects.get_by_natural_key(os.environ['E2E_TARGET']); " + code,
  ]).toString();
  const line = out.split('\n').find((l) => l.startsWith('OUT='));
  if (!line) throw new Error('manage.py shell не повернув OUT=');
  return line.slice(4).trim();
}

function tokens(container: string, email: string): Record<Kind, string> {
  const raw = backendShell(
    container, email,
    'from notifications.tokens import make_token; '
    + "print('OUT=' + ','.join(make_token(user.pk, k) for k in ('listing_expiring', 'saved_search')))",
  );
  const [expiring, search] = raw.split(',');
  return { listing_expiring: expiring, saved_search: search };
}

/** Number of unsubscribe records by kind (listing_expiring, saved_search). */
function unsubscribeCounts(container: string, email: string): string {
  return backendShell(
    container, email,
    'from notifications.models import EmailUnsubscribe as E; '
    + "print('OUT=' + ','.join(str(E.objects.filter(user=user, kind=k).count()) "
    + "for k in ('listing_expiring', 'saved_search')))",
  );
}

test.describe('One-link unsubscribe', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('success: the page unsubscribes once by itself, «Повернути підписку» undoes it; foreign kind untouched',
    async ({ page, request, uniqueEmail }) => {
      test.setTimeout(120_000);
      const container = backendContainer();
      test.skip(!container, 'Немає docker/контейнера backend e2e-стека');
      const password = e2ePassword();
      await registerViaApi(request, uniqueEmail, password);
      const link = tokens(container, uniqueEmail);

      // GET does not change the state (mail scanners open links in advance)
      const probe = await request.get(`/api/v1/notifications/unsubscribe/${link.listing_expiring}/`);
      expect(probe.status()).toBe(200);
      expect((await probe.json()).unsubscribed).toBe(false);
      expect(unsubscribeCounts(container, uniqueEmail)).toBe('0,0');

      const posts: string[] = [];
      page.on('request', (r) => {
        if (r.method() === 'POST' && r.url().includes('/notifications/unsubscribe/')) posts.push(r.url());
      });
      await page.goto(`/unsubscribe/${link.listing_expiring}`);
      await expect(page.getByRole('heading', { name: /Ви відписалися від листів про/ })).toBeVisible();
      expect(posts).toHaveLength(1);
      expect(unsubscribeCounts(container, uniqueEmail)).toBe('1,0');

      // a token of one kind does not unsubscribe from another
      const other = await request.get(`/api/v1/notifications/unsubscribe/${link.saved_search}/`);
      expect((await other.json()).unsubscribed).toBe(false);

      await page.getByRole('button', { name: 'Повернути підписку' }).click();
      await expect(page.getByRole('heading', { name: /Підписку на листи про .* повернено/ })).toBeVisible();
      expect(unsubscribeCounts(container, uniqueEmail)).toBe('0,0');
      expect(posts).toHaveLength(2);
    });

  test('error: wrong token — «Посилання недійсне або застаріле», no record is created', async ({ page, request }) => {
    const bad = await request.post('/api/v1/notifications/unsubscribe/неправильний-токен/', { data: {} });
    expect(bad.status()).toBe(400);
    await page.goto('/unsubscribe/неправильний-токен');
    await expect(page.getByRole('heading', { name: 'Посилання недійсне або застаріле' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Повернути підписку' })).toHaveCount(0);
  });

  test('the page is not indexed and does not send Referer', async ({ page }) => {
    await page.goto('/unsubscribe/неправильний-токен');
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', /noindex/);
    await expect(page.locator('meta[name="referrer"]')).toHaveAttribute('content', 'no-referrer');
  });
});

test.describe('Payment history', () => {
  let paymentsOn = false;

  test.beforeAll(async ({ playwright, baseURL }) => {
    const ctx = await playwright.request.newContext({ baseURL });
    const flags = await (await ctx.get('/api/v1/site-settings/')).json();
    paymentsOn = Boolean(flags.c2c_enabled && flags.payments_enabled);
    await ctx.dispose();
  });

  test.describe('buyer', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('success: own rows with status labels, link to the listing, no foreign payment', async ({ page }) => {
      test.skip(!paymentsOn, 'Платежі вимкнені на цьому стеку (PAYMENTS_ENABLED=false)');
      await page.goto('/me/payments');
      await expect(page.getByRole('heading', { name: 'Платежі' })).toBeVisible();
      const rows = page.getByTestId('payment-row');
      await expect(rows.first()).toBeVisible();
      for (const label of ['Оплачено', 'Очікує оплати', 'Відхилено', 'Повернено']) {
        await expect(rows.filter({ hasText: label }).first()).toBeVisible();
      }
      const link = rows.getByRole('link', { name: /Mazda CX-5/ }).first();
      await expect(link).toHaveAttribute('href', /^\/local\/\d+$/);
      // a foreign payment (55 UAH, seller) is absent from the table
      await expect(page.getByText(/(^|\s)55\s*грн/)).toHaveCount(0);
    });

    test('API: a foreign order_id is absent in the mine/ response, no LiqPay fields', async ({ api }) => {
      test.skip(!paymentsOn, 'Платежі вимкнені на цьому стеку (PAYMENTS_ENABLED=false)');
      const res = await (await api('buyer')).get('/api/v1/payments/mine/');
      expect(res.status()).toBe(200);
      const text = await res.text();
      expect(text).not.toContain('E2E-PAY-FOREIGN');
      expect(text).not.toContain('liqpay');
    });

    test('payments off: «Платні послуги тимчасово недоступні», no «Платежі» item in the menu', async ({ page }) => {
      test.skip(paymentsOn, 'Сценарій для стека з PAYMENTS_ENABLED=false');
      await page.goto('/me');
      await expect(page.getByRole('main').getByRole('link', { name: /Профіль/ })).toBeVisible();
      await expect(page.getByRole('link', { name: /^Платежі/ })).toHaveCount(0);
      await page.goto('/me/payments');
      await expect(page.getByText('Платні послуги тимчасово недоступні')).toBeVisible();
    });

    test('payments on: the «Платежі» item is in the account menu', async ({ page }) => {
      test.skip(!paymentsOn, 'Платежі вимкнені на цьому стеку (PAYMENTS_ENABLED=false)');
      await page.goto('/me');
      await expect(page.getByRole('main').getByRole('link', { name: /^Платежі/ })).toBeVisible();
    });
  });

  test.describe('guest', () => {
    test.use({ storageState: { cookies: [], origins: [] } });

    test('/me/payments leads to login, mine/ without a session - 401', async ({ page, request }) => {
      await page.goto('/me/payments');
      await expect(page).toHaveURL(/\/login/);
      expect((await request.get('/api/v1/payments/mine/')).status()).toBe(401);
    });
  });
});
