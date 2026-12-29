import { describe, expect, it } from 'vitest';
import { agentSegment, isPageView } from './agent-traffic';
import { buildLlmsTxt, type LlmsInput } from './llms';
import { buildRobotsRules, SEARCH_AGENTS, TRAINING_AGENTS } from './robots-rules';
import { buildMetadata, hasFilters, truncateDescription } from './seo';

const SITE = 'http://localhost:3000';

describe('description', () => {
  it('fits as it is up to the limit', () => {
    expect(truncateDescription('  a \n b ')).toBe('a b');
    expect(truncateDescription('x'.repeat(160))).toBe('x'.repeat(160));
    expect(truncateDescription('x'.repeat(161))).toBe(`${'x'.repeat(159)}…`);
  });
  it('is cut between words unless that loses too much', () => {
    expect(truncateDescription('один два три чотири', 14)).toBe('один два три…');
    expect(truncateDescription('а бвгдежзиклмноп', 10)).toBe('а бвгдежз…');
    // The space is exactly at 60%: the word is cut.
    expect(truncateDescription('абвгде жзиклмн', 10)).toBe('абвгде жз…');
    expect(truncateDescription('абвгдеє зиклмн', 10)).toBe('абвгдеє…');
    expect(truncateDescription('абвг дежзи к', 6)).toBe('абвг…');
  });
});

describe('metadata of a page', () => {
  const base = { title: 'Авто', description: 'Опис', path: '/ua' };
  it('address, names and the picture of the site', () => {
    const image = { url: `${SITE}/opengraph-image`, width: 1200, height: 630, alt: 'AUTOforYOU - авто з США під ключ' };
    expect(buildMetadata(base)).toEqual({
      title: 'Авто', description: 'Опис', alternates: { canonical: `${SITE}/ua` },
      openGraph: { title: 'Авто | AUTOforYOU', description: 'Опис', url: `${SITE}/ua`, siteName: 'AUTOforYOU', locale: 'uk_UA', type: 'website', images: [image] },
      twitter: { card: 'summary_large_image', title: 'Авто | AUTOforYOU', description: 'Опис', images: [image] },
    });
  });
  it('a title taken as it is', () => {
    const m = buildMetadata({ ...base, absoluteTitle: true });
    expect([m.title, m.openGraph?.title]).toEqual([{ absolute: 'Авто' }, 'Авто']);
  });
  it('own pictures', () => {
    const given = buildMetadata({ ...base, image: 'https://cdn.example/1.jpg', ownImage: true });
    const image = { url: 'https://cdn.example/1.jpg', width: 1200, height: 630, alt: 'Авто' };
    expect([given.openGraph?.images, given.twitter?.images]).toEqual([[image], [image]]);
    const file = buildMetadata({ ...base, ownImage: true });
    expect(file.openGraph).not.toHaveProperty('images');
    expect(file.twitter).not.toHaveProperty('images');
  });
  it('pages closed for search', () => {
    expect(buildMetadata(base)).not.toHaveProperty('robots');
    expect(buildMetadata({ ...base, noindex: true }).robots).toEqual({ index: false, follow: true });
    expect(buildMetadata({ ...base, noindex: true, followLinks: false }).robots).toEqual({ index: false, follow: false });
  });
  it('a filter in the address, but not the number of the page', () => {
    expect([{}, { page: '2' }, { make: '' }, { make: undefined }, { make: [''] }].map((q) => hasFilters(q))).toEqual([false, false, false, false, false]);
    expect([{ make: 'BMW' }, { page: '2', make: ['BMW'] }].map((q) => hasFilters(q))).toEqual([true, true]);
  });
});

describe('robots', () => {
  const common = { allow: ['/'], disallow: ['/me'] };
  it('without a decision bots follow the common rule', () => {
    expect(buildRobotsRules(common, {})).toEqual([{ userAgent: '*', ...common }]);
    expect(buildRobotsRules(common, { search: 'yes', training: '' })).toHaveLength(1);
  });
  it('an allowed bot still may not read private pages, a refused one reads nothing', () => {
    expect(buildRobotsRules(common, { search: 'allow', training: 'disallow' })).toEqual([
      { userAgent: '*', ...common }, { userAgent: SEARCH_AGENTS, ...common }, { userAgent: TRAINING_AGENTS, disallow: '/' },
    ]);
  });
});

describe('visits of AI', () => {
  it.each([
    ['Mozilla/5.0 (compatible; GPTBot/1.2)', '', '', 'ai_bot_visit'], ['mozilla perplexitybot/1.0', '', '', 'ai_bot_visit'],
    ['Mozilla/5.0 Chrome', 'https://chatgpt.com/c/1', '', 'ai_referral'], ['Chrome', 'https://www.perplexity.ai/', '', 'ai_referral'],
    ['Chrome', '', 'ChatGPT.com', 'ai_referral'], ['Chrome', 'https://CHAT.OPENAI.COM/', '', 'ai_referral'],
    ['Chrome', 'https://notchatgpt.com/', '', null], ['Chrome', 'https://chatgpt.com.evil.example/', '', null], ['Chrome', 'chatgpt.com', 'google', null], ['', '', '', null],
  ])('%s, from %s, %s', (agent, referrer, utm, segment) => expect(agentSegment(agent, referrer, utm)).toBe(segment));

  it.each([
    ['GET', '/ua', null, true], ['GET', '/ua', 'document', true], ['GET', '/ua', 'empty', false], ['POST', '/ua', null, false], ['HEAD', '/ua', 'document', false],
    ['GET', '/opengraph-image', null, false], ['GET', '/local/5/twitter-image-abc1', null, false], ['GET', '/opengraph-image/x', null, true],
    ['GET', '/my-opengraph-image', null, true],
  ])('%s %s (%s)', (method, path, dest, page) => expect(isPageView(method, path, dest)).toBe(page));
});

describe('llms.txt', () => {
  const EMPTY: LlmsInput = { siteUrl: `${SITE}//`, apiUrl: 'http://api.example/', landings: [], howItWorks: false, faq: [], customsTitle: null, apiDocsPublic: false };
  const headings = (text: string) => text.split('\n').filter((l) => l.startsWith('## '));
  it('names only what is published', () => {
    const text = buildLlmsTxt(EMPTY);
    expect(headings(text)).toEqual(['## Калькулятор', '## Умови']);
    expect(text).toContain(`- [Калькулятор вартості](${SITE}/calculator)`);
    expect(text).toContain('http://api.example/api/v1/pricing/calculate/?auction_price_usd=8000');
    expect(text).not.toContain('/api/schema/');
    expect(text.startsWith('# AUTOforYOU\n\n> Орієнтовний розрахунок')).toBe(true);
    for (const page of ['terms', 'rules', 'refund', 'privacy']) expect(text).toContain(`](${SITE}/${page})`);
    expect(text).not.toMatch(/\n{3,}/);
    expect(text).not.toContain('undefined');
  });
  it('lists models, answers and the description of the API when they are open', () => {
    const text = buildLlmsTxt({
      ...EMPTY, landings: [{ slug: 'bmw-x5', make: 'BMW', model: 'X5\n' }], howItWorks: true, customsTitle: 'Митниця',
      faq: [{ question: 'Скільки \n часу?', answer: ' 2  місяці ' }], apiDocsPublic: true,
    });
    expect(headings(text)).toEqual(['## Калькулятор', '## Пригон авто з США', '## Як це працює', '## Часті питання', '## Умови']);
    for (const line of [`- [Усі моделі](${SITE}/prigon)`, `- [BMW X5](${SITE}/prigon/bmw-x5)`, `- [Як працює пригон](${SITE}/how-it-works)`,
      `- [Митниця](${SITE}/customs)`, '- Скільки часу? 2 місяці', '- Опис API (OpenAPI): http://api.example/api/schema/']) {
      expect(text.split('\n')).toContain(line);
    }
  });
  it('one published page is enough for its heading', () => {
    expect(buildLlmsTxt({ ...EMPTY, customsTitle: 'Митниця' })).not.toContain('/how-it-works');
    expect(buildLlmsTxt({ ...EMPTY, howItWorks: true })).not.toContain('/customs');
  });
});
