import type { SiteSettings, User } from '@/lib/types';

/**
 * One answer to "is this section shown?" for the header, the mobile menu, the footer, the home page
 * and the cabinet (13.11). Labels, order and icons stay with each place; only the condition lives here.
 * It hides links and nothing else: access is decided by requireModule, proxy.ts and the API.
 */
export interface SectionFlags {
  /** Local catalog is visible. */
  c2c: boolean;
  /** Full C2C mode. Otherwise the API closes chat, deals and saved searches; own listings are only hidden. */
  social: boolean;
  /** Direct dialogs with masters: open whatever the C2C flags say (9.71). */
  directMasters: boolean;
  payments: boolean;
  lots: boolean;
  b2b: boolean;
  dealers: boolean;
  shipments: boolean;
  services: boolean;
  /** Feed of clients' requests to masters; only inside the directory. */
  serviceFeed: boolean;
}

/** Pages that answer 404 until their content is published. */
export interface SectionContent {
  landings: boolean;
  howItWorks: boolean;
  about: boolean;
  customs: boolean;
  prices: boolean;
  cases: boolean;
  blog: boolean;
}

type SectionUser = Partial<Pick<User, 'role' | 'is_admin_role' | 'is_verified_dealer' | 'is_staff'>>;

export interface SectionContext {
  flags: SectionFlags;
  content: SectionContent;
  user?: SectionUser | null;
}

/** What the layout knows on the server; the user is added on the client. */
export type SiteSections = Pick<SectionContext, 'flags' | 'content'>;

const RULES: Record<string, (c: SectionContext) => boolean> = {
  '/ua': c => c.flags.c2c,
  '/sell': c => c.flags.c2c,
  // The submission form itself: closed in the seeding mode.
  '/local/new': c => c.flags.social,
  '/listings': c => c.flags.lots,
  '/prigon': c => c.content.landings,
  '/how-it-works': c => c.content.howItWorks,
  '/about': c => c.content.about,
  '/customs': c => c.content.customs,
  '/prices': c => c.content.prices,
  '/cases': c => c.content.cases,
  '/blog': c => c.content.blog,
  // A verified dealer has nothing to apply for.
  '/dealers/apply': c => c.flags.dealers && c.user?.is_verified_dealer !== true,
  // Open in the seeding mode too: the API of the page is closed with the catalogue only.
  '/me/dealer-page': c => c.flags.c2c && c.user?.is_verified_dealer === true,
  '/broker/leads': c => c.user?.role === 'broker' || c.user?.is_admin_role === true,
  '/admin/': c => c.user?.is_staff === true,
  // Same audience as the page and IsVerifiedDealerOrAdmin on the API.
  '/b2b': c => c.flags.b2b && (c.user?.is_verified_dealer === true || c.user?.is_admin_role === true),
  '/me/shipments': c => c.flags.shipments,
  // In the seeding mode the API leaves local listings out of favourites, so without lots the list stays empty.
  '/me/favorites': c => c.flags.lots || c.flags.social,
  '/me/messages': c => c.flags.social || c.flags.directMasters,
  // Searches of private ads and subscriptions for import lots (11.10).
  '/me/saved-searches': c => c.flags.social || c.flags.lots,
  '/me/local-listings': c => c.flags.social,
  '/me/deals': c => c.flags.social,
  '/me/payments': c => c.flags.payments,
  '/services': c => c.flags.services,
  '/me/master': c => c.flags.services,
  '/me/master-requests': c => c.flags.services,
  '/me/master-requests/feed': c => c.flags.serviceFeed,
  '/services/request': c => c.flags.serviceFeed,
  '/me/service-requests': c => c.flags.services,
  '/me/masters': c => c.flags.services,
};

/** Paths without a rule are always shown. The hash is ignored: `/how-it-works#faq` follows its page. */
export function isSectionVisible(href: string, context: SectionContext): boolean {
  const rule = RULES[href.split('#')[0]];
  return rule ? rule(context) : true;
}

export function visibleLinks<T extends { href: string }>(links: T[], context: SectionContext): T[] {
  return links.filter(l => isSectionVisible(l.href, context));
}

type FlagSettings = Partial<Pick<SiteSettings,
  'c2c_enabled' | 'c2c_public_posting_enabled' | 'payments_enabled' | 'lots_enabled' | 'b2b_enabled' | 'dealers_enabled' | 'shipments_enabled'
  | 'services_enabled' | 'service_feed_enabled' | 'direct_messages_enabled'>>;

/** null (the API is down) closes everything. */
export function sectionFlags(s: FlagSettings | null): SectionFlags {
  const c2c = s?.c2c_enabled === true;
  return {
    c2c,
    social: c2c && s?.c2c_public_posting_enabled === true,
    directMasters: s?.direct_messages_enabled === true && s?.services_enabled === true,
    payments: c2c && s?.payments_enabled === true,
    lots: s?.lots_enabled === true,
    b2b: s?.b2b_enabled === true,
    dealers: s?.dealers_enabled === true,
    shipments: s?.shipments_enabled === true,
    services: s?.services_enabled === true,
    serviceFeed: s?.service_feed_enabled === true,
  };
}
