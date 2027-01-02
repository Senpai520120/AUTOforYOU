'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import Avatar from '@/components/ui/Avatar';
import CountBadge from '@/components/ui/CountBadge';
import { useId, useState, type ReactNode } from 'react';
import { LogIn, LogOut, Menu, UserPlus, X, type LucideIcon } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { Sheet, SheetClose, SheetContent, SheetTitle, SheetTrigger } from '@/components/shadcn/sheet';
import { ownDisplayName } from '@/lib/avatar';
import { ACCOUNT_MENU_LABELS, SELL_LABEL } from '@/lib/labels';
import type { User } from '@/lib/types';
import { cn, ICON_STROKE } from '@/lib/utils';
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
  /** null — a guest, unless `identityUnknown`. */
  user: User | null;
  identityUnknown: boolean;
  accountLinks: AccountLink[];
  onLogout: () => void;
}

/** Burger menu below lg: a side sheet with the same items as the desktop header. */
export default function MobileNav({ links, infoLinks, sell, user, identityUnknown, accountLinks, onLogout }: Props) {
  const pathname = usePathname();
  // Open "on this route": a pathname change closes the menu without setState in an effect.
  const [openPath, setOpenPath] = useState<string | null>(null);
  const open = openPath === pathname;
  const close = () => setOpenPath(null);
  const hasUnread = accountLinks.some(l => l.unread > 0);

  const item = 'flex w-full shrink-0 items-center gap-3 min-h-11 rounded-full border border-transparent px-4 text-left text-sm font-medium transition-colors motion-reduce:transition-none hover:bg-header-foreground/10 aria-[current=page]:border-header-foreground/25 aria-[current=page]:bg-header-foreground/15';
  const isCurrent = (href: string) => pathname === href || (href !== '/me' && pathname.startsWith(`${href}/`));
  const navLink = (l: NavLink & Partial<Pick<AccountLink, 'unread' | 'unreadText'>>) => (
    <Link key={l.href} href={l.href} onClick={close} aria-current={isCurrent(l.href) ? 'page' : undefined}
      className={item}>
      <RowContent icon={l.icon} label={l.label} />
      {!!l.unread && <CountBadge count={l.unread} text={l.unreadText} tone="accent" className="ml-auto" />}
    </Link>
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
        className="inset-y-auto top-2 right-2 h-[calc(100dvh-1rem)] gap-0 overflow-hidden rounded-3xl border border-header-foreground/15 bg-header text-header-foreground shadow-xl supports-[backdrop-filter]:bg-header/90 supports-[backdrop-filter]:backdrop-blur-md">
        <div className="flex items-center justify-between py-2 pr-2 pl-5">
          <SheetTitle className="text-header-foreground">Меню</SheetTitle>
          <SheetClose asChild>
            <Button type="button" variant="ghost" size="icon" aria-label="Закрити"
              className="rounded-full text-header-foreground hover:bg-header-foreground/10 hover:text-header-foreground focus-visible:ring-header-foreground">
              <X className="size-6" strokeWidth={ICON_STROKE} aria-hidden="true" />
            </Button>
          </SheetClose>
        </div>
        <nav aria-label="Мобільне меню" className="flex min-h-0 flex-1 flex-col">
          <div className="flex min-h-0 flex-1 flex-col overflow-y-auto overscroll-contain px-2 py-1">
            {/* One column, groups with captions; icons on every item (owner, 2027-01-02, replaces 10.36 item 6). */}
            {user && (
              <Link href="/me/profile" onClick={close} className={cn(item, 'min-h-14 px-2')}>
                <Avatar name={ownDisplayName(user)} url={user.avatar_url} size={44} eager />
                <span className="min-w-0 truncate">{ownDisplayName(user) || user.email}</span>
              </Link>
            )}
            {sell && (
              <Link href="/local/new" onClick={close} className="mx-2 my-2 flex min-h-11 shrink-0 items-center justify-center rounded-full border border-header-foreground/40 px-4 text-sm font-medium hover:bg-header-foreground/10">
                {SELL_LABEL}
              </Link>
            )}
            {links.length > 0 && <MenuGroup title="Каталог">{links.map(navLink)}</MenuGroup>}
            {!identityUnknown && (
              <MenuGroup title="Кабінет">
                {user ? accountLinks.map(navLink) : (
                  <>
                    <Link href="/login" onClick={close} className={item}><RowContent icon={LogIn} label="Увійти" /></Link>
                    <Link href="/register" onClick={close} className={item}><RowContent icon={UserPlus} label="Реєстрація" /></Link>
                  </>
                )}
              </MenuGroup>
            )}
            {infoLinks.length > 0 && <MenuGroup title="Інформація">{infoLinks.map(navLink)}</MenuGroup>}
          </div>
          {/* Outside the scrolled list: on the screen whatever the browser bar covers. */}
          {user && (
            <div className="shrink-0 border-t border-header-foreground/10 p-2 pb-[max(0.5rem,env(safe-area-inset-bottom))]">
              <button type="button" onClick={() => { close(); onLogout(); }} className={item}>
                <RowContent icon={LogOut} label={ACCOUNT_MENU_LABELS.logout} />
              </button>
            </div>
          )}
        </nav>
      </SheetContent>
    </Sheet>
  );
}

function RowContent({ icon: Icon, label }: { icon: LucideIcon; label: string }) {
  return (
    <>
      <Icon className="size-5 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
      {label}
    </>
  );
}

function MenuGroup({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id} data-testid="mobile-menu-group" className="shrink-0 border-b border-header-foreground/10 py-1 last:border-b-0">
      <p id={id} className="px-4 pt-2 pb-1 text-xs uppercase tracking-wide text-header-foreground/70">{title}</p>
      {children}
    </div>
  );
}
