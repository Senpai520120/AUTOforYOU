/**
 * 13.11: every page has a way in, and lib/sections.ts decides which links are shown.
 * Reads the sources, needs neither a browser nor the stack:
 *   npx playwright test sections.spec.ts --project=chromium --no-deps
 */
import fs from 'fs';
import path from 'path';
import { test, expect } from './fixtures';
import { isSectionVisible, sectionFlags, type SectionContext } from '../lib/sections';

const ROOT = path.join(__dirname, '..');

/** Pages nobody links to on purpose. A new page without a link and without a reason here fails the test. */
const NO_LINK_ON_PURPOSE: Record<string, string> = {
  '/verify-email': 'opened from the confirmation email',
  '/password-reset/confirm': 'opened from the password reset email',
  '/email-change/confirm': 'opened from the letter to the new address',
  '/email-change/cancel': 'opened from the letter to the old address',
  '/email-change/undo': 'opened from the letter to the previous address after the change',
  '/register/google': 'opened by the redirect of the Google sign-in of a new person',
  '/register/telegram': 'opened by the redirect of the Telegram sign-in of a new person',
  '/unsubscribe/[token]': 'opened from any notification email',
  '/ua/cars/[make]/[model]': 'linked from the page of the make, the address is built by hubPath() (9.9)',
  '/ua/cities/[region]/[city]/[make]': 'linked from the page of the make, the address is built by hubPath() (9.9)',
  '/shared-calculation': 'opened from a calculation link its owner has sent',
  '/l/[slug]': 'opened from an advertisement, closed to search engines (9.30)',
};

function sources(dir: string): string[] {
  return fs.readdirSync(path.join(ROOT, dir), { recursive: true, encoding: 'utf-8' })
    .map(f => path.posix.join(dir, f.split(path.sep).join('/')))
    .filter(f => /\.tsx?$/.test(f) && !/\.stories\./.test(f));
}

/** app/(group)/a/[id]/page.tsx -> /a/[id] */
const routeOf = (file: string) =>
  `/${file.split('/').slice(1, -1).filter(s => !s.startsWith('(')).join('/')}`;

/** Internal links in one source file; `${id}` becomes one path segment, query and hash are dropped. */
function linksIn(source: string): string[] {
  return [...source.matchAll(/(?:\bhref\s*[=:]\s*\{?|\b(?:push|replace|redirect)\()\s*(["'`])(\/.*?)\1/g)]
    .map(m => m[2].replace(/\$\{[^}]*\}/g, '*').split(/[?#]/)[0]);
}

function leadsTo(link: string, route: string): boolean {
  const a = link.split('/');
  const b = route.split('/');
  return a.length === b.length && b.every((seg, i) => (seg.startsWith('[') ? a[i] !== '' : a[i] === seg));
}

const files = ['app', 'components', 'lib'].flatMap(sources);
const pages = files.filter(f => /^app\/.*page\.tsx$/.test(f) && f !== 'app/page.tsx');
const links = files.flatMap(file => linksIn(fs.readFileSync(path.join(ROOT, file), 'utf-8')).map(href => ({ href, file })));
// A link from the page to itself (pagination, "back") is not a way in.
const orphans = pages.filter(p => !links.some(l => l.file !== p && leadsTo(l.href, routeOf(p)))).map(routeOf);

test.describe('13.11: pages without incoming links', () => {
  test('every page has a link or a reason', () => {
    expect(pages.length).toBeGreaterThan(30);
    expect(orphans.filter(r => !(r in NO_LINK_ON_PURPOSE))).toEqual([]);
  });

  test('there is no extra one in the list of exceptions', () => {
    expect(Object.keys(NO_LINK_ON_PURPOSE).filter(r => !orphans.includes(r))).toEqual([]);
  });
});

const closed: SectionContext = {
  flags: sectionFlags(null),
  content: { landings: false, howItWorks: false, about: false, customs: false, prices: false, cases: false, blog: false },
  user: null,
};
const withFlags = (s: Parameters<typeof sectionFlags>[0]): SectionContext => ({ ...closed, flags: sectionFlags(s) });
const shown = (paths: string[], c: SectionContext) => paths.filter(p => isSectionVisible(p, c));

test.describe('13.11: conditions for showing sections', () => {
  test('API unavailable: everything with a condition is closed; a page without a condition is visible', () => {
    expect(shown(['/ua', '/sell', '/listings', '/prigon', '/how-it-works', '/about', '/customs', '/prices', '/cases', '/blog', '/broker/leads', '/me/messages', '/me/payments'], closed)).toEqual([]);
    expect(isSectionVisible('/me/profile', closed)).toBe(true);
  });

  const social = ['/me/messages', '/me/saved-searches', '/me/local-listings', '/me/deals'];
  test('in «засів» mode: the catalog is visible, correspondence and deals are not', () => {
    const seeding = withFlags({ c2c_enabled: true, c2c_public_posting_enabled: false });
    expect(shown(['/ua', '/sell', ...social], seeding)).toEqual(['/ua', '/sell']);
    expect(shown(social, withFlags({ c2c_enabled: true, c2c_public_posting_enabled: true }))).toEqual(social);
  });

  test('without the catalog, submission and payment open nothing', () => {
    const c = withFlags({ c2c_enabled: false, c2c_public_posting_enabled: true, payments_enabled: true });
    expect(shown(['/ua', '/me/payments', ...social], c)).toEqual([]);
    expect(isSectionVisible('/me/payments', withFlags({ c2c_enabled: true, payments_enabled: true }))).toBe(true);
  });

  test('lots - behind the flag, content pages - after publication', () => {
    expect(isSectionVisible('/listings', withFlags({ lots_enabled: true }))).toBe(true);
    const content = { ...closed, content: { landings: true, howItWorks: false, about: true, customs: true, prices: false, cases: false, blog: false } };
    expect(shown(['/prigon', '/how-it-works', '/how-it-works#faq-block-title', '/about', '/customs'], content)).toEqual(['/prigon', '/about', '/customs']);
  });

  test('«Стати дилером» - behind the flag and not for a verified dealer', () => {
    const on = withFlags({ dealers_enabled: true });
    expect(isSectionVisible('/dealers/apply', closed)).toBe(false);
    expect(isSectionVisible('/dealers/apply', on)).toBe(true);
    expect(isSectionVisible('/dealers/apply', { ...on, user: { role: 'dealer', is_verified_dealer: false } })).toBe(true);
    expect(isSectionVisible('/dealers/apply', { ...on, user: { role: 'dealer', is_verified_dealer: true } })).toBe(false);
  });

  test('13.14: wholesale lots - behind the flag, only for a verified dealer and admin', () => {
    const on = withFlags({ b2b_enabled: true });
    const seenBy = (c: SectionContext, user: SectionContext['user']) => isSectionVisible('/b2b', { ...c, user });
    const dealer = { role: 'dealer', is_verified_dealer: true } as const;
    expect(seenBy(on, dealer)).toBe(true);
    expect(seenBy(on, { role: 'admin', is_admin_role: true })).toBe(true);
    expect(seenBy(on, { role: 'dealer', is_verified_dealer: false })).toBe(false);
    expect(seenBy(on, { role: 'buyer' })).toBe(false);
    expect(seenBy(on, null)).toBe(false);
    expect(seenBy(closed, dealer)).toBe(false);
  });

  test('13.14: containers - behind the flag; favorites - when there is something to keep', () => {
    expect(isSectionVisible('/me/shipments', closed)).toBe(false);
    expect(isSectionVisible('/me/shipments', withFlags({ shipments_enabled: true }))).toBe(true);
    expect(isSectionVisible('/me/favorites', withFlags({ c2c_enabled: true }))).toBe(false);
    expect(isSectionVisible('/me/favorites', withFlags({ c2c_enabled: true, c2c_public_posting_enabled: true }))).toBe(true);
    expect(isSectionVisible('/me/favorites', withFlags({ lots_enabled: true }))).toBe(true);
  });

  test('leads are seen only by broker and admin', () => {
    const as = (user: SectionContext['user']) => isSectionVisible('/broker/leads', { ...closed, user });
    expect(as({ role: 'broker' })).toBe(true);
    expect(as({ role: 'admin', is_admin_role: true })).toBe(true);
    expect(as({ role: 'buyer', is_admin_role: false })).toBe(false);
    expect(as({ role: 'dealer', is_verified_dealer: true })).toBe(false);
  });
});
