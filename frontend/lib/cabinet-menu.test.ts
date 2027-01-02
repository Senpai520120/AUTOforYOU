import { beforeEach, describe, expect, it } from 'vitest';
import {
  cabinetIcon, cabinetMenu, currentHref, hasSidebar, isCollapsedCookie, isSidebarCollapsed, rememberSidebar, SIDEBAR_COOKIE,
} from './cabinet-menu';
import { sectionFlags, type SectionContext } from './sections';
import type { AccountType } from './types';

const content = { landings: true, howItWorks: true, about: true, customs: true, prices: true, cases: true, blog: true };
const allOpen = sectionFlags({
  c2c_enabled: true, c2c_public_posting_enabled: true, payments_enabled: true, lots_enabled: true, b2b_enabled: true,
  dealers_enabled: true, shipments_enabled: true, services_enabled: true, service_feed_enabled: true,
});
const context = (user: SectionContext['user'] = { role: 'buyer' }, flags = allOpen): SectionContext => ({ flags, content, user });
const hrefs = (groups: { items: { href: string }[] }[]) => groups.flatMap(g => g.items.map(i => i.href));
const own = (types: AccountType[], user?: SectionContext['user']) => hrefs(cabinetMenu(context(user), types).own);

describe('the sections of the cabinet', () => {
  const REPAIR = ['/me/service-requests', '/me/masters', '/me/trusted-shops'];
  const IMPORT = ['/calculator', '/me/calculations', '/me/leads', '/me/shipments'];
  const ACCOUNT = ['/me/profile', '/me/notifications', '/me/complaints', '/me/telegram', '/me/security', '/me/data'];
  const SALES = ['/me/local-listings', '/me/messages', '/me/favorites', '/me/saved-searches', '/me/deals', '/me/payments'];

  it('a buyer', () => {
    expect(own(['private'])).toEqual([...IMPORT, ...SALES, '/me/master', ...REPAIR, ...ACCOUNT]);
    expect(hrefs(cabinetMenu(context(), []).other)).toEqual(['/dealers/apply']);
  });
  it('a master: own services first, selling is folded away', () => {
    expect(own(['master'])).toEqual([
      '/me/master-requests', '/me/master-requests/feed', '/me/master', ...IMPORT,
      '/me/messages', '/me/favorites', '/me/saved-searches', ...REPAIR, ...ACCOUNT,
    ]);
    expect(hrefs(cabinetMenu(context(), ['master']).other)).toEqual(['/me/local-listings', '/me/deals', '/me/payments', '/dealers/apply']);
  });
  it('a verified dealer', () => {
    const dealer = own(['dealer'], { role: 'buyer', is_verified_dealer: true });
    expect(dealer.slice(0, 3)).toEqual(['/me/local-listings', '/me/dealer-page', '/me/messages']);
    expect(dealer).toContain('/b2b');
    expect(dealer).not.toContain('/dealers/apply');
  });
  it('a broker: the work queue on top, the admin only for staff', () => {
    expect(own([], { role: 'broker' })[0]).toBe('/broker/leads');
    expect(own([], { role: 'broker' })).not.toContain('/admin/');
    expect(own([], { role: 'broker', is_staff: true }).slice(0, 2)).toEqual(['/broker/leads', '/admin/']);
  });
  it('closed modules hide their sections and empty groups', () => {
    const closed = cabinetMenu(context({ role: 'buyer' }, sectionFlags(null)), ['master']);
    expect(hrefs([...closed.own, ...closed.other])).toEqual(['/calculator', '/me/calculations', '/me/leads', '/me/trusted-shops', ...ACCOUNT]);
    expect(closed.own.map(g => g.id)).toEqual(['import', 'repair', 'account']);
  });
  it('has an icon for a section whoever asks', () => {
    expect(cabinetIcon('/me/master-requests/feed')).toBeDefined();
    expect(cabinetIcon('/me')).not.toBe(cabinetIcon('/me/profile'));
  });
});

describe('where the side panel is', () => {
  it.each(['/me', '/me/profile', '/me/local-listings/import'])('%s has it', path => expect(hasSidebar(path)).toBe(true));
  it.each(['/', '/messages', '/metrics', '/men', '/calculator'])('%s has not', path => expect(hasSidebar(path)).toBe(false));

  const ITEMS = ['/me', '/me/master-requests', '/me/master-requests/feed', '/me/local-listings'];
  it.each([
    ['/me', '/me'],
    ['/me/master-requests', '/me/master-requests'],
    ['/me/master-requests/feed', '/me/master-requests/feed'],
    ['/me/master-requests/5', '/me/master-requests'],
    ['/me/local-listings/import', '/me/local-listings'],
    ['/me/profile', undefined],
    ['/me/local-listings-old', undefined],
  ])('on %s the current item is %s', (path, current) => expect(currentHref(path, ITEMS)).toBe(current));
});

describe('the remembered state', () => {
  const stored = () => document.cookie.match(new RegExp(`${SIDEBAR_COOKIE}=([^;]*)`))?.[1];
  beforeEach(() => rememberSidebar(false));

  it('only «collapsed» folds the panel', () => {
    expect(isCollapsedCookie('collapsed')).toBe(true);
    for (const value of [undefined, '', 'expanded', 'true', '1', 'Collapsed']) expect(isCollapsedCookie(value)).toBe(false);
  });
  it('is written when folded and removed when expanded', () => {
    expect(stored()).toBeUndefined();
    rememberSidebar(true);
    expect(stored()).toBe('collapsed');
    rememberSidebar(false);
    expect(stored()).toBeUndefined();
  });
  it('is read back in the browser', () => {
    rememberSidebar(true);
    expect(isSidebarCollapsed()).toBe(true);
    rememberSidebar(false);
    expect(isSidebarCollapsed()).toBe(false);
  });
});
