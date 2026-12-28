import { describe, expect, it } from 'vitest';
import { isSectionVisible, sectionFlags, visibleLinks, type SectionContext, type SectionFlags } from './sections';

const OFF = sectionFlags(null);
const NONE = { landings: false, howItWorks: false, about: false, customs: false, prices: false, cases: false, blog: false };
const seen = (href: string, part: { flags?: Partial<SectionFlags>; content?: Partial<typeof NONE>; user?: SectionContext['user'] } = {}) =>
  isSectionVisible(href, { flags: { ...OFF, ...part.flags }, content: { ...NONE, ...part.content }, user: part.user });

describe('what the settings open', () => {
  it('nothing without settings or with empty ones', () => {
    expect(Object.values(OFF).some(Boolean)).toBe(false);
    expect(sectionFlags({})).toEqual(OFF);
  });
  it.each([
    ['c2c_enabled', 'c2c'], ['lots_enabled', 'lots'], ['b2b_enabled', 'b2b'], ['dealers_enabled', 'dealers'],
    ['shipments_enabled', 'shipments'], ['services_enabled', 'services'], ['service_feed_enabled', 'serviceFeed'],
  ])('%s opens only its own section', (setting, flag) => {
    expect(sectionFlags({ [setting]: true })).toEqual({ ...OFF, [flag]: true });
  });
  it.each([
    ['c2c_public_posting_enabled', 'c2c_enabled', { c2c: true, social: true }],
    ['payments_enabled', 'c2c_enabled', { c2c: true, payments: true }],
    ['direct_messages_enabled', 'services_enabled', { services: true, directMasters: true }],
  ])('%s needs %s', (setting, base, flags) => {
    expect(sectionFlags({ [setting]: true })).toEqual(OFF);
    expect(sectionFlags({ [setting]: true, [base]: true })).toEqual({ ...OFF, ...flags });
  });
});

describe('links', () => {
  const FLAG_LINKS: [string, (keyof SectionFlags)[]][] = [
    ['/ua', ['c2c']], ['/sell', ['c2c']], ['/local/new', ['social']], ['/listings', ['lots']], ['/me/shipments', ['shipments']],
    ['/me/favorites', ['lots', 'social']], ['/me/messages', ['social', 'directMasters']], ['/me/saved-searches', ['social', 'lots']],
    ['/me/local-listings', ['social']], ['/me/deals', ['social']], ['/me/payments', ['payments']], ['/services', ['services']],
    ['/me/master', ['services']], ['/me/master-requests', ['services']], ['/me/master-requests/feed', ['serviceFeed']],
    ['/services/request', ['serviceFeed']], ['/me/service-requests', ['services']], ['/me/masters', ['services']], ['/dealers/apply', ['dealers']],
  ];
  it.each(FLAG_LINKS)('%s is shown by %j and by nothing else', (href, flags) => {
    const shownBy = (Object.keys(OFF) as (keyof SectionFlags)[]).filter((flag) => seen(href, { flags: { [flag]: true } }));
    expect(shownBy.sort()).toEqual([...flags].sort());
    expect(seen(href)).toBe(false);
  });

  it.each([
    ['/prigon', 'landings'], ['/how-it-works', 'howItWorks'], ['/about', 'about'], ['/customs', 'customs'], ['/prices', 'prices'],
    ['/cases', 'cases'], ['/blog', 'blog'],
  ])('%s waits for its published content', (href, content) => {
    const shownBy = Object.keys(NONE).filter((name) => seen(href, { content: { [name]: true } }));
    expect(shownBy).toEqual([content]);
    expect(seen(`${href}#faq`)).toBe(false);
    expect(seen(`${href}#faq`, { content: { [content]: true } })).toBe(true);
  });

  it('staff, brokers and dealers see their own pages', () => {
    const guest = null;
    expect([seen('/broker/leads', { user: guest }), seen('/broker/leads', { user: { role: 'buyer' } })]).toEqual([false, false]);
    expect([seen('/broker/leads', { user: { role: 'broker' } }), seen('/broker/leads', { user: { is_admin_role: true } })]).toEqual([true, true]);
    expect([seen('/admin/', { user: guest }), seen('/admin/', { user: { is_admin_role: true } }), seen('/admin/', { user: { is_staff: true } })])
      .toEqual([false, false, true]);
  });

  it('wholesale lots: the section and the right together', () => {
    const flags = { b2b: true };
    expect(seen('/b2b', { flags })).toBe(false);
    expect(seen('/b2b', { flags, user: { role: 'dealer' } })).toBe(false);
    expect(seen('/b2b', { flags, user: { is_verified_dealer: true } })).toBe(true);
    expect(seen('/b2b', { flags, user: { is_admin_role: true } })).toBe(true);
    expect(seen('/b2b', { user: { is_verified_dealer: true, is_admin_role: true } })).toBe(false);
  });

  it('a verified dealer has a page and nothing to apply for', () => {
    const dealer = { is_verified_dealer: true };
    expect(seen('/dealers/apply', { flags: { dealers: true }, user: dealer })).toBe(false);
    expect(seen('/dealers/apply', { flags: { dealers: true }, user: {} })).toBe(true);
    expect(seen('/me/dealer-page', { flags: { c2c: true }, user: dealer })).toBe(true);
    expect(seen('/me/dealer-page', { flags: { c2c: true }, user: {} })).toBe(false);
    expect(seen('/me/dealer-page', { flags: { c2c: true } })).toBe(false);
    expect(seen('/me/dealer-page', { user: dealer })).toBe(false);
  });

  it('a page without a rule is always shown; a list keeps its order', () => {
    expect(seen('/contacts')).toBe(true);
    const links = ['/contacts', '/ua', '/blog', '/privacy'].map((href) => ({ href }));
    expect(visibleLinks(links, { flags: OFF, content: { ...NONE, blog: true } }).map((l) => l.href)).toEqual(['/contacts', '/blog', '/privacy']);
  });
});
