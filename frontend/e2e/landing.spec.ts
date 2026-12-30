/**
 * E2E: "Import from the USA" model pages (task 2.16b).
 *
 * Data: e2e_seed creates the published `e2e-toyota-camry` (calculation by rates from seed_rates) and the
 * draft `e2e-draft`.
 * SSR and sitemap are cached by fetch (LANDING_REVALIDATE_SECONDS), and the pages could have been opened
 * before
 * e2e_seed, so the first checks are wrapped in toPass with a reload. The sums are taken from the public API
 * and compared with what is shown: the frontend calculates nothing.
 */
import type { Page, Request } from '@playwright/test';
import { test, expect } from './fixtures';
import { expectNoRequest } from './helpers/network';
import { ONE_LOOK, PAGE_CACHE } from './helpers/timeouts';

const API = process.env.E2E_API_URL ?? 'http://localhost';
const SLUG = 'e2e-toyota-camry';
const URL = `/prigon/${SLUG}`;
const LEADS_URL = (r: Request) => r.url().endsWith('/api/v1/leads/') && r.method() === 'POST';

test.use({ storageState: { cookies: [], origins: [] } });

async function openLanding(page: Page) {
  await expect(async () => {
    await page.goto(URL);
    await expect(page.getByTestId('landing-total-usd')).toBeVisible(ONE_LOOK);
  }).toPass(PAGE_CACHE);
}

const digits = (s: string | null) => Number((s ?? '').replace(/\D/g, ''));

async function fillLead(page: Page, name: string, consent = true) {
  const form = page.getByTestId('lead-form');
  await form.getByLabel("Ім'я").fill(name);
  await form.getByLabel('Телефон').fill('0671234567');
  if (consent) await form.getByLabel(/обробку персональних даних/).check();
  await form.getByLabel(/передачу моїх контактних даних партнеру/).check();
}

test('home page shows the same turnkey total as the model page', async ({ page, request }) => {
  const { calculation } = await (await request.get(`${API}/api/v1/landings/${SLUG}/`)).json();
  const row = page.getByTestId('hero-estimates').getByRole('link', { name: /Toyota Camry/ });
  await expect(async () => {
    await page.goto('/');
    await expect(row).toBeVisible(ONE_LOOK);
  }).toPass(PAGE_CACHE);
  const usd = Math.round(Number(calculation.total_usd_full));
  const uah = Math.round(Number(calculation.total_uah));
  expect((await row.textContent())?.replace(/\s/g, '')).toContain(`$${usd}${uah}грн`);
});

test.describe('Model page', () => {
  test('success: H1, total = API, "approximate", date of rates, term, SEO, sitemap, form pre-filled', async ({ page, request }) => {
    test.setTimeout(150_000);
    await openLanding(page);
    const api = await (await request.get(`${API}/api/v1/landings/${SLUG}/`)).json();

    await expect(page.getByTestId('landing-h1')).toHaveText('Пригон [E2E] Toyota Camry з США — ціна під ключ');
    // 9.51: the list of «not included» is the same as in the API (the text is edited in the admin)
    expect(api.calculation.exclusions.length).toBeGreaterThan(0);
    await expect(page.getByTestId('calc-exclusions')).toContainText(api.calculation.exclusions[0]);
    expect(digits(await page.getByTestId('landing-total-usd').textContent()))
      .toBe(Math.round(Number(api.calculation.total_usd_full)));
    // 10.1: «РАЗОМ» includes excise, VAT and the pension fee, so it is strictly more than the sum without
    // customs payments
    expect(Number(api.calculation.total_usd_full)).toBeGreaterThan(Number(api.calculation.total_usd));
    expect(digits(await page.getByTestId('landing-total-uah').textContent()))
      .toBe(Math.round(Number(api.calculation.total_uah)));
    await expect(page.getByTestId('landing-estimate')).toHaveText('Орієнтовний розрахунок');
    // 13.5: the note next to the totals is the admin text.
    const rates = await (await request.get('/api/v1/pricing/rates/')).json();
    expect(api.calculation.is_demo).toBe(true);
    await expect(page.getByTestId('landing-demo')).toHaveText(rates.demo_banner.text);
    const [y, m, d] = (api.calculation.rates_valid_from as string).split('-');
    await expect(page.getByTestId('landing-rates-date')).toContainText(`${d}.${m}.${y}`);
    await expect(page.getByTestId('landing-term')).toContainText('[E2E] 2-3 місяці');
    await expect(page.getByTestId('landing-included')).toContainText('[E2E] Аукціонний збір');
    await expect(page.getByTestId('landing-disclaimer')).toContainText('Послугу пригону надає партнер');
    await expect(page.getByTestId('landing-calc-link')).toHaveAttribute('href', /^\/calculator\?.*engine_cc=2000/);
    await expect(page.getByRole('navigation', { name: 'Корисні посилання' }).getByRole('link', { name: 'Як працює пригон' })).toHaveAttribute('href', '/how-it-works');

    // SEO: canonical, OG, robots are not noindex.
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', new RegExp(`/prigon/${SLUG}$`));
    await expect(page.locator('meta[property="og:title"]')).toHaveAttribute('content', /Пригон \[E2E\] Toyota Camry з США/);
    await expect(page.locator('meta[property="og:image"]')).toHaveCount(1);
    // The root layout always gives robots "index, follow"; we check that there is no noindex.
    expect(await page.locator('meta[name="robots"]').getAttribute('content')).not.toContain('noindex');
    expect(await page.content()).not.toContain('ПЕРЕВІРИТИ');

    // The form is pre-filled with make/model and budget from the calculation; there is no sticky panel on
    // desktop.
    await expect(page.getByTestId('lead-vehicle')).toContainText('[E2E] Toyota Camry');
    await expect(page.getByLabel(/Бюджет/)).toHaveValue(String(Math.round(Number(api.calculation.total_usd_full))));
    await expect(page.getByRole('navigation', { name: 'Заявка на пригон', includeHidden: true })).toBeHidden();

    // Sitemap: the page is there, the draft is not.
    await expect(async () => {
      const xml = await (await request.get('/sitemap.xml')).text();
      expect(xml).toContain(`/prigon/${SLUG}`);
      expect(xml).not.toContain('/prigon/e2e-draft');
    }).toPass({ timeout: 60_000, intervals: [5_000] });
  });

  test('request: 201, source=landing, code AFY; substitution of sums in the request does not change the snapshot', async ({ page, request, api }) => {
    test.setTimeout(150_000);
    await openLanding(page);
    const landing = await (await request.get(`${API}/api/v1/landings/${SLUG}/`)).json();
    const name = `[E2E] Лендінг ${Date.now()}`;
    // The client "substitutes" the sums and the snapshot: the server must ignore them.
    await page.route((u) => u.pathname.endsWith('/api/v1/leads/'), async (route) => {
      if (route.request().method() !== 'POST') return route.continue();
      const body = route.request().postDataJSON();
      await route.continue({
        postData: JSON.stringify({ ...body, total_usd: '1.00', total_usd_full: '1.00', total_uah: '1.00', calculation_snapshot: { total_usd: '1.00', total_usd_full: '1.00' } }),
      });
    });
    await fillLead(page, name);
    const [resp, req] = await Promise.all([
      page.waitForResponse((r) => LEADS_URL(r.request())),
      page.waitForRequest(LEADS_URL),
      page.getByTestId('lead-form').getByRole('button', { name: 'Надіслати' }).click(),
    ]);
    expect(resp.status()).toBe(201);
    expect(req.postDataJSON()).toMatchObject({ source: 'landing', landing_slug: SLUG });
    await expect(page.getByTestId('lead-success')).toContainText(/Заявку №AFY-\d{4}-\d+ отримано/);

    const broker = await api('broker');
    const list = await (await broker.get(`/api/v1/broker/leads/?search=${encodeURIComponent(name)}`)).json();
    expect(list.results).toHaveLength(1);
    const detail = await (await broker.get(`/api/v1/broker/leads/${list.results[0].id}/`)).json();
    expect(detail.calculation_snapshot.total_usd).toBe(landing.calculation.total_usd);
    expect(detail.calculation_snapshot.total_usd_full).toBe(landing.calculation.total_usd_full);
  });

  test('without consent to personal data processing the request is not sent', async ({ page }) => {
    test.setTimeout(150_000);
    await openLanding(page);
    await fillLead(page, '[E2E] Без згоди', false);
    await expectNoRequest(page, LEADS_URL, async () => {
      await page.getByTestId('lead-form').getByRole('button', { name: 'Надіслати' }).click();
    });
    await expect(page.getByText('Потрібна згода на обробку персональних даних.')).toBeVisible();
  });

  test('bypass: draft and non-existent page — 404, they are not in the sitemap', async ({ page, request }) => {
    for (const slug of ['e2e-draft', 'no-such-model']) {
      const res = await page.goto(`/prigon/${slug}`);
      expect(res?.status()).toBe(404);
      expect((await request.get(`${API}/api/v1/landings/${slug}/`)).status()).toBe(404);
    }
    const xml = await (await request.get('/sitemap.xml')).text();
    expect(xml).not.toContain('no-such-model');
    expect(xml).not.toContain('e2e-draft');
  });

  test('index /prigon: the "from" price = the price on the model page, date of rates, intro from the admin', async ({ page, request }) => {
    test.setTimeout(150_000);
    const api = await (await request.get(`${API}/api/v1/landings/${SLUG}/`)).json();
    await expect(async () => {
      await page.goto('/prigon');
      await expect(page.getByTestId('landing-index-item').first()).toBeVisible(ONE_LOOK);
      await expect(page.getByTestId('landing-index-intro')).toContainText('[E2E] Вступ хабу пригону.', ONE_LOOK);
    }).toPass(PAGE_CACHE);
    const card = page.getByTestId('landing-index-item').filter({ hasText: '[E2E] Toyota Camry' });
    expect(digits(await card.getByTestId('landing-index-price').textContent()))
      .toBe(Math.round(Number(api.calculation.total_usd_full)));
    await expect(card).toContainText('Орієнтовно');
    const [y, m, d] = (api.calculation.rates_valid_from as string).split('-');
    await expect(card).toContainText(`ставки від ${d}.${m}.${y}`);
  });

  test('index /prigon: published models are there, drafts are not', async ({ page }) => {
    test.setTimeout(150_000);
    await expect(async () => {
      await page.goto('/prigon');
      await expect(page.getByTestId('landing-index-item').first()).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await expect(page.getByTestId('landing-index')).toContainText('[E2E] Toyota Camry');
    await expect(page.getByTestId('landing-index')).not.toContainText('Чернетка');
  });

  test('"How import works": the block of popular models leads to the model page', async ({ page }) => {
    test.setTimeout(150_000);
    await expect(async () => {
      await page.goto('/how-it-works');
      await expect(page.getByTestId('popular-model').first()).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await page.getByTestId('popular-models').getByRole('link', { name: '[E2E] Toyota Camry' }).click();
    await expect(page).toHaveURL(new RegExp(`/prigon/${SLUG}$`));
  });

  test('transition to the calculator: price is pre-filled; garbage in the parameter does not break the page', async ({ page, request }) => {
    test.setTimeout(150_000);
    await openLanding(page);
    const api = await (await request.get(`${API}/api/v1/landings/${SLUG}/`)).json();
    await page.getByTestId('landing-calc-link').click();
    await expect(page).toHaveURL(/\/calculator\?.*auction_price_usd=/);
    await expect(page.locator('#auction_price_usd')).toHaveValue(String(Number(api.calculation.inputs.auction_price_usd)));
    for (const junk of ['abc', '-5', '0', '99999999999', '<script>']) {
      const res = await page.goto(`/calculator?auction_price_usd=${encodeURIComponent(junk)}`);
      expect(res?.status()).toBe(200);
      await expect(page.locator('#auction_price_usd')).toHaveValue('');  // 10.17: an empty field, not someone else's value
    }
  });

  // Task 10.9: links to landings (header, footer, home page), breadcrumbs, «Схожі моделі».
  // The fetch server cache (LANDING_REVALIDATE_SECONDS) could have remembered an empty list before e2e_seed:
  // toPass with reload.
  test('header: «Ціни за моделями» leads to /prigon @smoke', async ({ page }) => {
    test.setTimeout(150_000);
    await expect(async () => {
      await page.goto('/calculator');
      await expect(page.getByRole('banner').getByRole('link', { name: 'Ціни за моделями' })).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await page.getByRole('banner').getByRole('link', { name: 'Ціни за моделями' }).click();
    await expect(page).toHaveURL(/\/prigon$/);
    await expect(page.getByRole('heading', { level: 1, name: 'Пригон авто з США' })).toBeVisible();
  });

  test('footer: «Пригон авто з США» leads to /prigon @smoke', async ({ page }) => {
    test.setTimeout(150_000);
    await expect(async () => {
      await page.goto('/calculator');
      await expect(page.getByTestId('footer-link-prigon')).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await page.getByTestId('footer-link-prigon').click();
    await expect(page).toHaveURL(/\/prigon$/);
  });

  test('home page: «Популярні моделі» with [E2E] Toyota Camry, without the draft, leads to the model page @smoke', async ({ page }) => {
    test.setTimeout(150_000);
    await expect(async () => {
      await page.goto('/');
      await expect(page.getByTestId('popular-models')).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    const block = page.getByTestId('popular-models');
    await expect(block).not.toContainText('Чернетка');
    await expect(block.getByTestId('popular-model').first()).toBeVisible();
    await expect(block.getByRole('link', { name: 'Усі моделі' })).toHaveAttribute('href', '/prigon');
    await block.getByRole('link', { name: '[E2E] Toyota Camry' }).click();
    await expect(page).toHaveURL(new RegExp(`/prigon/${SLUG}$`));
  });

  test('model page: visible breadcrumbs match BreadcrumbList, the last one has no link @smoke', async ({ page }) => {
    test.setTimeout(150_000);
    await openLanding(page);
    const nav = page.getByRole('navigation', { name: 'Хлібні крихти' });
    const items = nav.getByRole('listitem');
    await expect(items).toHaveCount(3);
    await expect(nav.getByRole('link')).toHaveCount(2);
    await expect(nav.getByRole('link', { name: 'Головна' })).toHaveAttribute('href', '/');
    await expect(nav.getByRole('link', { name: 'Пригон авто з США' })).toHaveAttribute('href', '/prigon');
    const last = nav.locator('[aria-current="page"]');
    await expect(last).toHaveCount(1);
    await expect(last).toHaveText('[E2E] Toyota Camry');
    await expect(last).not.toHaveAttribute('href', /.*/);

    const ld = await page.locator('script[type="application/ld+json"]').allTextContents();
    const list = ld.map((t) => JSON.parse(t)).flat().find((b) => b['@type'] === 'BreadcrumbList');
    const names = list.itemListElement.map((c: { name: string }) => c.name);
    expect(names).toEqual(['Головна', 'Пригон авто з США', '[E2E] Toyota Camry']);
    const html = (await items.allTextContents()).map((t) => t.replace('›', '').trim());
    expect(html).toEqual(names);
  });

  test('model page: «Схожі моделі» with another model, without the current one, no longer than the limit (6) @smoke', async ({ page }) => {
    test.setTimeout(150_000);
    // e2e_seed publishes two [E2E] landings of one make: Toyota Camry (current) and Honda Accord.
    await expect(async () => {
      await page.goto(URL);
      await expect(page.getByTestId('similar-models')).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    const block = page.getByTestId('similar-models');
    await expect(block.getByRole('link', { name: '[E2E] Honda Accord' })).toHaveAttribute('href', '/prigon/e2e-honda-accord');
    await expect(block).not.toContainText('Toyota Camry');
    await expect(block).not.toContainText('Чернетка');
    expect(await block.getByTestId('popular-model').count()).toBeLessThanOrEqual(6);
  });

  test('10.10: «Коротко про модель» and FAQ on Camry; FAQPage JSON-LD matches the questions', async ({ page }) => {
    test.setTimeout(150_000);
    await openLanding(page);
    const facts = page.getByTestId('model-facts');
    await expect(facts).toContainText('Коротко про модель');
    await expect(facts).toContainText('[E2E] XV70');
    await expect(facts).toContainText('Бензин');
    await expect(facts).toContainText('2000 см³');
    const faq = page.getByTestId('model-faq');
    await expect(faq.getByTestId('model-faq-item')).toHaveCount(2);
    await faq.getByText('[E2E] Перше питання?').click();
    await expect(faq.getByText('[E2E] Перша відповідь.')).toBeVisible();
    await expect(page.getByText('[E2E] Неактивне питання?')).toHaveCount(0);

    const ld = await page.locator('script[type="application/ld+json"]').allTextContents();
    const block = ld.map((t) => JSON.parse(t)).flat().find((b) => b['@type'] === 'FAQPage');
    expect(block['@context']).toBe('https://schema.org');
    const names = block.mainEntity.map((q: { name: string }) => q.name);
    expect(names).toEqual(['[E2E] Перше питання?', '[E2E] Друге питання?']);
    expect(block.mainEntity[0].acceptedAnswer.text).toBe('[E2E] Перша відповідь.');
  });

  test('10.10: without FAQ and without generation (Honda Accord) there is no FAQ block and no FAQPage', async ({ page }) => {
    test.setTimeout(150_000);
    await expect(async () => {
      await page.goto('/prigon/e2e-honda-accord');
      await expect(page.getByTestId('landing-h1')).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await expect(page.getByTestId('model-faq')).toHaveCount(0);
    await expect(page.getByText('Поширені запитання')).toHaveCount(0);
    await expect(page.getByTestId('model-facts')).not.toContainText('Покоління');
    const ld = await page.locator('script[type="application/ld+json"]').allTextContents();
    const types = ld.map((t) => JSON.parse(t)).flat().map((b) => b['@type']);
    expect(types).not.toContain('FAQPage');
  });

  test.fixme('LAND-2 → «Пригон» and «Популярні моделі» hidden when the directory is empty (needs a stack without landings)', async () => {});

  test.fixme('LAND-1 → Next SSR request is not intercepted by page.route: check the error with the API down (no backend)', async () => {});
});

test.describe('model page on mobile @mobile', () => {
  test('sticky panel «Залишити заявку» is visible and leads to the form', async ({ page }) => {
    test.setTimeout(150_000);
    await openLanding(page);
    const bar = page.getByRole('navigation', { name: 'Заявка на пригон', includeHidden: true });
    await expect(bar).toBeVisible();
    await bar.getByRole('button', { name: 'Залишити заявку' }).click();
    await expect(page.getByTestId('lead-form')).toBeInViewport();
    await expect(page.getByLabel("Ім'я")).toBeFocused();
  });

  test.describe('with a cookie banner', () => {
    test.use({ cookieBanner: true });

    test('the bar stands above the banner and does not cover the end of the footer', async ({ page }) => {
      test.setTimeout(150_000);
      await openLanding(page);
      const bar = page.getByRole('navigation', { name: 'Заявка на пригон' });
      const banner = page.getByRole('dialog', { name: 'Налаштування файлів cookie' });
      // The bar moves up only after hydration, and the banner is visible before it.
      await expect(banner.getByRole('button', { name: 'Прийняти всі' })).toBeEnabled();
      const barBox = (await bar.boundingBox())!;
      expect(barBox.y + barBox.height).toBeLessThanOrEqual((await banner.boundingBox())!.y + 1);
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      await expect.poll(async () => {
        const footer = (await page.getByRole('contentinfo').boundingBox())!;
        return footer.y + footer.height - (await bar.boundingBox())!.y;
      }).toBeLessThanOrEqual(1);
    });
  });

  test('burger menu: «Ціни за моделями» leads to /prigon', async ({ page }) => {
    test.setTimeout(150_000);
    await expect(async () => {
      await page.goto('/calculator');
      await page.getByRole('button', { name: 'Меню' }).click();
      await expect(page.getByRole('navigation', { name: 'Мобільне меню' }).getByRole('link', { name: 'Ціни за моделями' })).toBeVisible(ONE_LOOK);
    }).toPass(PAGE_CACHE);
    await page.getByRole('navigation', { name: 'Мобільне меню' }).getByRole('link', { name: 'Ціни за моделями' }).click();
    await expect(page).toHaveURL(/\/prigon$/);
  });
});
