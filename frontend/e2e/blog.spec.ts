/**
 * E2E: blog (9.31). e2e_seed makes one published article and one draft; SSR and sitemap are fetch-cached,
 * so the first check retries.
 */
import { test, expect } from './fixtures';
import { PAGE_CACHE } from './helpers/timeouts';
import { parseBlogText, parseInline } from '../lib/blog-text';

const ARTICLE = '/blog/e2e-article';

test.describe('Blog (9.31)', () => {
  test('a published article is reachable from the footer and known to search engines', async ({ page, request }) => {
    test.setTimeout(90_000);
    await expect(async () => {
      expect((await page.goto('/blog'))?.status()).toBe(200);
      expect(await (await request.get('/sitemap.xml')).text()).toContain(`${ARTICLE}</loc>`);
    }).toPass(PAGE_CACHE);
    await expect(page.getByRole('contentinfo').getByRole('link', { name: 'Блог', exact: true })).toBeVisible();

    await page.getByRole('link', { name: '[E2E] Стаття блогу' }).click();
    await expect(page).toHaveURL(new RegExp(`${ARTICLE}$`));
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('[E2E] Стаття блогу');
    await expect(page.getByRole('heading', { level: 2, name: '[E2E] Підзаголовок' })).toBeVisible();
    const body = page.getByTestId('blog-body');
    await expect(body.getByRole('listitem')).toHaveText('[E2E] пункт');
    await expect(body.getByRole('link', { name: 'Калькулятор' })).toHaveAttribute('href', '/calculator');
    // HTML in the text is shown, not executed.
    await expect(body).toContainText('<b>не тег</b>');
    await expect(body.locator('b')).toHaveCount(0);

    const scripts = await page.locator('script[type="application/ld+json"]').allTextContents();
    const article = scripts.map((s) => JSON.parse(s)).find((d) => d['@type'] === 'Article');
    expect(article).toMatchObject({ headline: '[E2E] Стаття блогу', publisher: { '@type': 'Organization' } });
    expect(article.author).toEqual(article.publisher);
  });

  test('a draft and an unknown address answer 404 and stay out of the list and the sitemap', async ({ page, request }) => {
    for (const path of ['/blog/e2e-draft', '/blog/e2e-unknown']) {
      expect((await page.goto(path))?.status(), path).toBe(404);
    }
    expect((await request.get('/api/v1/content/blog/e2e-draft/')).status()).toBe(404);
    expect(await (await request.get('/api/v1/content/blog/')).text()).not.toContain('e2e-draft');
    expect(await (await request.get('/sitemap.xml')).text()).not.toContain('e2e-draft');
  });
});

test.describe('Blog text format (9.31)', () => {
  test('only http(s) and internal addresses become links', () => {
    for (const href of ['https://example.com/a', 'http://example.com', '/calculator']) {
      expect(parseInline(`[x](${href})`), href).toEqual([{ text: 'x', href }]);
    }
    for (const href of ['javascript:alert`1`', 'data:text/html,x', '//evil.example', '/\\evil.example', 'ftp://x']) {
      expect(parseInline(`[x](${href})`), href).toEqual([`[x](${href})`]);
    }
  });

  test('subheadings, lists and paragraphs; HTML stays text', () => {
    expect(parseBlogText('## A\n### B\n\n- one\n- two\n1. first\n\n<i>x</i>\nnext')).toEqual([
      { type: 'h2', content: ['A'] },
      { type: 'h3', content: ['B'] },
      { type: 'ul', items: [['one'], ['two']] },
      { type: 'ol', items: [['first']] },
      { type: 'p', content: ['<i>x</i>\nnext'] },
    ]);
  });
});
