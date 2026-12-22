'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { ClipboardList, Gavel, MapPin, Ship, type LucideIcon } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';
import type { NavLink } from '@/components/layout/nav-links';

/** Icon per section; an unknown link falls back to a map pin so no circle renders empty. */
const ICONS: Record<string, LucideIcon> = {
  '/ua': MapPin,
  '/prigon': Ship,
  '/listings': Gavel,
  '/broker/leads': ClipboardList,
};

/**
 * Desktop header navigation: a row of round icon buttons; the section name slides out of the circle
 * on hover and on keyboard focus (docs/design/UNSLOP_REDESIGN.md, "Навигация").
 *
 * The label is real text inside the link, so it is the accessible name even while collapsed.
 * Reveal is CSS only: a grid column animates 0fr -> 1fr, the label never leaves the DOM.
 * The current section keeps its label open and gets a filled glyph circle (10.36 item 2: active = filled); on touch screens (no hover) all labels stay open;
 * with reduced motion the label appears without the slide.
 */
export default function IconNav({ links }: { links: NavLink[] }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Розділи сайту" className="hidden items-center gap-2 text-sm md:flex">
      {links.map(l => {
        const Icon = ICONS[l.href] ?? MapPin;
        const current = pathname === l.href || pathname.startsWith(`${l.href}/`);
        return (
          <Link
            key={l.href}
            href={l.href}
            aria-current={current ? 'page' : undefined}
            data-testid="icon-nav-link"
            className="group inline-flex min-h-11 items-center rounded-full border border-header-foreground/20 p-[3px] transition-colors duration-200 hover:border-header-foreground/50 hover:bg-header-foreground/10 focus-visible:border-header-foreground/50 aria-[current=page]:border-header-foreground/50"
          >
            <span data-testid="icon-nav-glyph" className="inline-flex size-9 shrink-0 items-center justify-center rounded-full transition-colors group-aria-[current=page]:bg-header-foreground group-aria-[current=page]:text-header">
              <Icon className="size-[18px]" strokeWidth={ICON_STROKE} aria-hidden="true" />
            </span>
            <span
              data-testid="icon-nav-label"
              className="grid grid-cols-[0fr] transition-[grid-template-columns] duration-300 ease-out group-hover:grid-cols-[1fr] group-focus-visible:grid-cols-[1fr] group-aria-[current=page]:grid-cols-[1fr] motion-reduce:transition-none [@media(hover:none)]:grid-cols-[1fr]"
            >
              <span className="overflow-hidden whitespace-nowrap">
                <span className="block pr-3 pl-0.5">{l.label}</span>
              </span>
            </span>
          </Link>
        );
      })}
    </nav>
  );
}
