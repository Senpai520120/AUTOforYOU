'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { ChevronDown } from 'lucide-react';
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from '@/components/shadcn/dropdown-menu';
import type { NavLink } from '@/components/layout/nav-links';
import { NAV_MENU_LABELS } from '@/lib/labels';
import { ICON_STROKE } from '@/lib/utils';

const ITEM = 'min-h-11 items-center rounded-full px-2.5 whitespace-nowrap transition-colors hover:bg-header-foreground/10';

/**
 * Desktop header navigation: words, never an icon alone (13.12). What does not fit below xl moves into
 * "more", so the row never wraps and no label is dropped.
 */
export default function DesktopNav({ links, more }: { links: NavLink[]; more: NavLink[] }) {
  const pathname = usePathname();
  const current = (href: string) => (pathname === href || pathname.startsWith(`${href}/`) ? 'page' : undefined);
  const folded = links.filter(l => l.foldable);
  return (
    <nav aria-label="Розділи сайту" className="hidden items-center gap-0.5 text-sm lg:flex">
      {links.map(l => (
        <Link key={l.href} href={l.href} aria-current={current(l.href)}
          className={`${ITEM} ${l.foldable ? 'hidden xl:inline-flex' : 'inline-flex'} aria-[current=page]:bg-header-foreground aria-[current=page]:text-header`}>
          {l.label}
        </Link>
      ))}
      {(more.length > 0 || folded.length > 0) && (
        <DropdownMenu>
          <DropdownMenuTrigger className={`${ITEM} inline-flex cursor-pointer gap-1 ${more.length === 0 ? 'xl:hidden' : ''}`}>
            {NAV_MENU_LABELS.more}
            <ChevronDown className="size-4" strokeWidth={ICON_STROKE} aria-hidden="true" />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start">
            {[...folded, ...more].map(l => (
              <DropdownMenuItem key={l.href} asChild className={l.foldable ? 'xl:hidden' : undefined}>
                <Link href={l.href} aria-current={current(l.href)}>{l.label}</Link>
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </nav>
  );
}
