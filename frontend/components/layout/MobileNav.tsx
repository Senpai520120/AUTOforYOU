'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import Avatar from '@/components/ui/Avatar';
import CountBadge from '@/components/ui/CountBadge';
import { useId, useState, type ReactNode } from 'react';
import { Menu, X } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { Sheet, SheetClose, SheetContent, SheetTitle, SheetTrigger } from '@/components/shadcn/sheet';
import { ownDisplayName } from '@/lib/avatar';
import { ACCOUNT_MENU_LABELS, SELL_LABEL } from '@/lib/labels';
import type { User } from '@/lib/types';
import { ICON_STROKE } from '@/lib/utils';
import type { NavLink } from '@/components/layout/nav-links';

export interface AccountLink extends NavLink {
  unread: number;
  unreadText?: string;
}

interface Props {
  links: NavLink[];
  infoLinks: NavLink[];
  /** Submitting a listing is open: the separate button. */
  sell: boolean;
  /** null — a guest. */
  user: User | null;
  accountLinks: AccountLink[];
  onLogout: () => void;
}

/** Burger menu below lg: a side sheet with the same items as the desktop header. */
export default function MobileNav({ links, infoLinks, sell, user, accountLinks, onLogout }: Props) {
  const pathname = usePathname();
  // Open "on this route": a pathname change closes the menu without setState in an effect.
  const [openPath, setOpenPath] = useState<string | null>(null);
  const open = openPath === pathname;
  const close = () => setOpenPath(null);
  const hasUnread = accountLinks.some(l => l.unread > 0);

  const item = 'flex items-center min-h-11 px-4 py-3 text-sm font-medium hover:bg-header-foreground/10 transition-colors aria-[current=page]:bg-header-foreground/10';
  const isCurrent = (href: string) => pathname === href || (href !== '/me' && pathname.startsWith(`${href}/`));
  const navLink = (l: NavLink, extra = '') => (
    <Link key={l.href} href={l.href} onClick={close} aria-current={isCurrent(l.href) ? 'page' : undefined}
      className={`${item} ${l.className ?? ''} ${extra}`}>{l.label}</Link>
  );

  return (
    <Sheet open={open} onOpenChange={next => setOpenPath(next ? pathname : null)}>
      <SheetTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-label={hasUnread ? 'Меню, є непрочитані' : 'Меню'}
          className="relative min-h-11 lg:hidden shrink-0 px-2 text-header-foreground hover:bg-header-foreground/10 hover:text-header-foreground focus-visible:ring-header-foreground"
        >
          <Menu className="size-6" strokeWidth={ICON_STROKE} aria-hidden="true" />
          <span>Меню</span>
          {hasUnread && <span data-testid="menu-unread-dot" aria-hidden="true" className="absolute right-1.5 top-1.5 size-2.5 rounded-full bg-destructive lg:hidden" />}
        </Button>
      </SheetTrigger>
      <SheetContent data-on-dark showCloseButton={false} aria-describedby={undefined}
        className="gap-0 overflow-y-auto border-header-foreground/20 bg-header text-header-foreground">
        <div className="flex items-center justify-between py-2 pr-2 pl-4">
          <SheetTitle className="text-header-foreground">Меню</SheetTitle>
          <SheetClose asChild>
            <Button type="button" variant="ghost" size="icon" aria-label="Закрити"
              className="text-header-foreground hover:bg-header-foreground/10 hover:text-header-foreground focus-visible:ring-header-foreground">
              <X className="size-6" strokeWidth={ICON_STROKE} aria-hidden="true" />
            </Button>
          </SheetClose>
        </div>
        <nav aria-label="Мобільне меню" className="flex flex-col py-1">
          {/* One column, groups with captions, no icons on any item (10.36 item 6). */}
          {sell && (
            <Link href="/local/new" onClick={close} className="mx-4 my-2 flex min-h-11 items-center justify-center rounded-md border border-header-foreground/40 px-4 text-sm font-medium hover:bg-header-foreground/10">
              {SELL_LABEL}
            </Link>
          )}
          {links.length > 0 && <MenuGroup title="Каталог">{links.map(l => navLink(l))}</MenuGroup>}
          <MenuGroup title="Кабінет">
            {user ? (
              <>
                <div className="flex items-center gap-3 px-4 py-2">
                  <Avatar name={ownDisplayName(user)} url={user.avatar_url} size={40} />
                  <span className="min-w-0 truncate text-sm">{ownDisplayName(user) || user.email}</span>
                </div>
                {accountLinks.map(l => (
                  <Link key={l.href} href={l.href} onClick={close} aria-current={isCurrent(l.href) ? 'page' : undefined}
                    className={`${item} justify-between ${l.className ?? ''}`}>
                    {l.label}
                    {l.unread > 0 && (
                      <CountBadge count={l.unread} text={l.unreadText} />
                    )}
                  </Link>
                ))}
                <button type="button" onClick={() => { close(); onLogout(); }} className={`${item} text-left`}>{ACCOUNT_MENU_LABELS.logout}</button>
              </>
            ) : (
              <>
                <Link href="/login" onClick={close} className={item}>Увійти</Link>
                <Link href="/register" onClick={close} className={item}>Реєстрація</Link>
              </>
            )}
          </MenuGroup>
          {infoLinks.length > 0 && <MenuGroup title="Інформація">{infoLinks.map(l => navLink(l))}</MenuGroup>}
        </nav>
      </SheetContent>
    </Sheet>
  );
}

function MenuGroup({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id} data-testid="mobile-menu-group" className="border-b border-header-foreground/10 py-1 last:border-b-0">
      <p id={id} className="px-4 pt-2 pb-1 text-xs uppercase tracking-wide text-header-foreground/60">{title}</p>
      {children}
    </div>
  );
}
