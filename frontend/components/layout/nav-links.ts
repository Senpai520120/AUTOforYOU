import { ABOUT_LABEL, CATALOG_LABEL, HOW_IT_WORKS_LABEL, LANDING_INDEX_LABEL } from '@/lib/labels';

export interface NavLink {
  href: string;
  label: string;
  /** Extra class, e.g. the accent on the catalog in the mobile menu. */
  className?: string;
}

/**
 * Site sections in the header and in the mobile menu, in this order; lib/sections.ts decides which are shown.
 * The calculator is not here: it is the header's primary button.
 */
export const NAV_LINKS: NavLink[] = [
  { href: '/ua', label: CATALOG_LABEL, className: 'text-accent' },
  { href: '/prigon', label: LANDING_INDEX_LABEL },
  { href: '/listings', label: 'Лоти' },
  { href: '/broker/leads', label: 'Заявки' },
];

/** Secondary pages: only in the mobile menu, the desktop has them in the footer. */
export const INFO_LINKS: NavLink[] = [
  { href: '/how-it-works', label: HOW_IT_WORKS_LABEL },
  { href: '/about', label: ABOUT_LABEL },
];
