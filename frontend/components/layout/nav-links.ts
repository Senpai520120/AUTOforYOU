import {
  CarFront, ChartColumn, Gavel, Info, Landmark, Phone, Route, Ship, Tag, Wrench, type LucideIcon,
} from 'lucide-react';
import { cabinetIcon } from '@/lib/cabinet-menu';
import { ABOUT_LABEL, ACCOUNT_MENU_LABELS, CASES_LABEL, CONTACTS_LABEL, CUSTOMS_LABEL, NAV_MENU_LABELS, PRICES_LABEL } from '@/lib/labels';
import { isSectionVisible, visibleLinks, type SectionContext } from '@/lib/sections';
import type { AccountType } from '@/lib/types';

export interface NavLink {
  href: string;
  label: string;
  /** Shown in the mobile menu; the desktop row is words only. */
  icon: LucideIcon;
  /** Extra class, e.g. the accent on the catalog in the mobile menu. */
  className?: string;
  /** Below xl the desktop row has no room: the section moves into "more" with its text. */
  foldable?: boolean;
}

/** Import leads to the models, or to the process page while no model page is published. */
const importHref = (context: SectionContext) => ['/prigon', '/how-it-works'].find(href => isSectionVisible(href, context));

/** Sections in the header and the mobile menu, in this order; lib/sections.ts decides which are shown. */
export function mainLinks(context: SectionContext): NavLink[] {
  const imports = importHref(context);
  return visibleLinks([
    { href: '/ua', label: NAV_MENU_LABELS.catalog, icon: CarFront, className: 'text-accent' },
    ...(imports ? [{ href: imports, label: NAV_MENU_LABELS.import, icon: Ship }] : []),
    { href: '/services', label: NAV_MENU_LABELS.masters, icon: Wrench },
    { href: '/calculator', label: NAV_MENU_LABELS.calculator, icon: cabinetIcon('/calculator'), foldable: true },
  ], context);
}

/** The "more" menu and the information group of the mobile menu. */
export function moreLinks(context: SectionContext): NavLink[] {
  return visibleLinks([
    ...(importHref(context) === '/how-it-works' ? [] : [{ href: '/how-it-works', label: NAV_MENU_LABELS.howItWorks, icon: Route }]),
    { href: '/customs', label: CUSTOMS_LABEL, icon: Landmark },
    { href: '/prices', label: PRICES_LABEL, icon: Tag },
    { href: '/cases', label: CASES_LABEL, icon: ChartColumn },
    { href: '/listings', label: NAV_MENU_LABELS.lots, icon: Gavel },
    { href: '/about', label: ABOUT_LABEL, icon: Info },
    { href: '/contacts', label: CONTACTS_LABEL, icon: Phone },
  ], context);
}

/** Items of the signed-in user's menu, the same on desktop and mobile; "log out" follows them. */
export function accountLinks(context: SectionContext, accountTypes: AccountType[] = []): NavLink[] {
  const L = ACCOUNT_MENU_LABELS;
  return visibleLinks([
    { href: '/me', label: L.dashboard },
    ...(accountTypes.includes('master') ? [
      { href: '/me/master-requests', label: L.masterRequests },
      { href: '/me/master-requests/feed', label: L.requestFeed },
    ] : []),
    { href: '/me/leads', label: L.leads },
    { href: '/me/calculations', label: L.calculations },
    { href: '/me/favorites', label: L.favorites },
    { href: '/me/local-listings', label: L.listings },
    { href: '/me/messages', label: L.messages },
    { href: '/me/notifications', label: L.notifications },
    { href: '/me/telegram', label: L.telegram },
    { href: '/broker/leads', label: L.brokerLeads },
    { href: '/b2b', label: L.wholesale },
  ], context).map(l => ({ ...l, icon: cabinetIcon(l.href) }));
}
