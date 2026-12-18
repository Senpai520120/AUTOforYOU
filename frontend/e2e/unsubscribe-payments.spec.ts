/**
 * E2E: відписка одним посиланням і історія платежів (задача 4.9).
 *
 * Токен відписки береться без публічного ендпоінта: `manage.py shell` у контейнері backend e2e-стека
 * (як в account-hardening.spec.ts; контейнер шукається за label compose-проєкту E2E_COMPOSE_PROJECT, за
 * замовчуванням autoforyou-e2e). Без docker сценарії відписки пропускаються. Підпис токена той самий, що й у листі.
 * Платежі: рядки `E2E-PAY-*` з `manage.py e2e_seed` (buyer: 4 статуси; seller: один чужий). Інтерфейс платежів
 * пропускається, якщо платежі вимкнені (PAYMENTS_ENABLED=false): тоді перевіряється «тимчасово недоступні».
 */
import { execFileSync } from 'child_process';
import { test, expect, storageStatePath } from './fixtures';
import { registerViaApi } from './helpers/captcha';

const consentInit = () => window.localStorage.setItem('cookie_consent', 'necessary');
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

/** Виконує код у `manage.py shell` backend-контейнера; значення повертає через рядок `OUT=...`. */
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

/** Кількість записів відписки по видах (listing_expiring, saved_search). */
function unsubscribeCounts(container: string, email: string): string {
  return backendShell(
    container, email,
    'from notifications.models import EmailUnsubscribe as E; '
    + "print('OUT=' + ','.join(str(E.objects.filter(user=user, kind=k).count()) "
    + "for k in ('listing_expiring', 'saved_search')))",
  );
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(consentInit);
});

test.describe('Відписка одним посиланням', () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test('успіх: сторінка сама відписує один раз, «Повернути підписку» знімає відписку; чужий вид не зачеплено',
    async ({ page, request, uniqueEmail }) => {
      test.setTimeout(120_000);
      const container = backendContainer();
      test.skip(!container, 'Немає docker/контейнера backend e2e-стека');
      const password = process.env.E2E_PASSWORD;
      if (!password) throw new Error('E2E_PASSWORD не задано.');
      await registerViaApi(request, uniqueEmail, password);
      const link = tokens(container, uniqueEmail);

      // GET стан не змінює (сканери пошти відкривають посилання наперед)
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

      // токен одного виду не відписує від іншого
      const other = await request.get(`/api/v1/notifications/unsubscribe/${link.saved_search}/`);
      expect((await other.json()).unsubscribed).toBe(false);

      await page.getByRole('button', { name: 'Повернути підписку' }).click();
      await expect(page.getByRole('heading', { name: /Підписку на листи про .* повернено/ })).toBeVisible();
      expect(unsubscribeCounts(container, uniqueEmail)).toBe('0,0');
      expect(posts).toHaveLength(2);
    });

  test('помилка: неправильний токен — «Посилання недійсне або застаріле», запис не створюється', async ({ page, request }) => {
    const bad = await request.post('/api/v1/notifications/unsubscribe/неправильний-токен/', { data: {} });
    expect(bad.status()).toBe(400);
    await page.goto('/unsubscribe/неправильний-токен');
    await expect(page.getByRole('heading', { name: 'Посилання недійсне або застаріле' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Повернути підписку' })).toHaveCount(0);
  });

  test('сторінка не індексується і не віддає Referer', async ({ page }) => {
    await page.goto('/unsubscribe/неправильний-токен');
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', /noindex/);
    await expect(page.locator('meta[name="referrer"]')).toHaveAttribute('content', 'no-referrer');
  });
});

test.describe('Історія платежів', () => {
  let paymentsOn = false;

  test.beforeAll(async ({ playwright, baseURL }) => {
    const ctx = await playwright.request.newContext({ baseURL });
    const flags = await (await ctx.get('/api/v1/site-settings/')).json();
    paymentsOn = Boolean(flags.c2c_enabled && flags.payments_enabled);
    await ctx.dispose();
  });

  test.describe('buyer', () => {
    test.use({ storageState: storageStatePath('buyer') });

    test('успіх: свої рядки з мітками статусів, посилання на оголошення, чужого платежу немає', async ({ page }) => {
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
      // чужий платіж (55 грн, seller) у таблиці відсутній
      await expect(page.getByText(/(^|\s)55\s*грн/)).toHaveCount(0);
    });

    test('API: чужий order_id у відповіді mine/ відсутній, полів LiqPay немає', async ({ api }) => {
      test.skip(!paymentsOn, 'Платежі вимкнені на цьому стеку (PAYMENTS_ENABLED=false)');
      const res = await (await api('buyer')).get('/api/v1/payments/mine/');
      expect(res.status()).toBe(200);
      const text = await res.text();
      expect(text).not.toContain('E2E-PAY-FOREIGN');
      expect(text).not.toContain('liqpay');
    });

    test('платежі вимкнені: «Платні послуги тимчасово недоступні», пункту «Платежі» в меню немає', async ({ page }) => {
      test.skip(paymentsOn, 'Сценарій для стека з PAYMENTS_ENABLED=false');
      await page.goto('/me');
      await expect(page.getByRole('link', { name: /Профіль/ })).toBeVisible();
      await expect(page.getByRole('link', { name: /^Платежі/ })).toHaveCount(0);
      await page.goto('/me/payments');
      await expect(page.getByText('Платні послуги тимчасово недоступні')).toBeVisible();
    });

    test('платежі ввімкнені: пункт «Платежі» є в меню кабінету', async ({ page }) => {
      test.skip(!paymentsOn, 'Платежі вимкнені на цьому стеку (PAYMENTS_ENABLED=false)');
      await page.goto('/me');
      await expect(page.getByRole('link', { name: /^Платежі/ })).toBeVisible();
    });
  });

  test.describe('гість', () => {
    test.use({ storageState: { cookies: [], origins: [] } });

    test('/me/payments веде на вхід, mine/ без сесії — 401', async ({ page, request }) => {
      await page.goto('/me/payments');
      await expect(page).toHaveURL(/\/login/);
      expect((await request.get('/api/v1/payments/mine/')).status()).toBe(401);
    });
  });
});
