'use client';
import Image from 'next/image';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import Avatar from '@/components/ui/Avatar';
import CountBadge from '@/components/ui/CountBadge';
import { useId, useRef, useState, type ReactNode } from 'react';
import { LogIn, LogOut, UserPlus, type LucideIcon } from 'lucide-react';
import { Dialog } from 'radix-ui';
import { Button } from '@/components/shadcn/button';
import { Sheet, SheetClose, SheetTitle, SheetTrigger } from '@/components/shadcn/sheet';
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

/** Shared with the header: the bar of the open menu has to lie exactly over it. */
export const HEADER_ROW = 'max-w-7xl mx-auto px-4 py-2 flex items-center justify-between gap-x-3';
export const LOGO_LINK = '-mx-2.5 flex items-center min-h-11 rounded-full px-2.5 font-medium text-xl shrink-0';

export function LogoWords() {
  return (
    <span className="flex gap-2">
      <span className="text-accent">AUTO</span>
      <span>forYOU</span>
    </span>
  );
}

const BURGER = 'min-h-11 shrink-0 px-2.5 text-header-foreground hover:bg-header-foreground/10 hover:text-header-foreground focus-visible:ring-header-foreground';

// The parts of the open menu move from the look of the header (the starting style and the closed state) to their own.
const MOVE = 'motion-safe:transition-[translate,rotate,opacity] motion-safe:duration-300';
const STRIPE = 'absolute left-1 h-[1.5px] w-4 rounded-full bg-current';
// Radix keeps a closing element mounted only while it has an animation of its own.
const LEAVE = 'motion-safe:data-[state=closed]:animate-[phone-menu-leave_300ms]';

/** The three stripes of the burger; in the open menu they cross. */
function Stripes({ cross = false }: { cross?: boolean }) {
  return (
    <span aria-hidden="true" className="relative size-6 shrink-0">
      <span className={cn(STRIPE, 'top-[5.25px]', cross && [MOVE, 'translate-y-1.5 rotate-45 starting:translate-y-0 starting:rotate-0 group-data-[state=closed]/menu:translate-y-0 group-data-[state=closed]/menu:rotate-0'])} />
      <span className={cn(STRIPE, 'top-[11.25px]', cross && [MOVE, 'opacity-0 starting:opacity-100 group-data-[state=closed]/menu:opacity-100'])} />
      <span className={cn(STRIPE, 'top-[17.25px]', cross && [MOVE, '-translate-y-1.5 -rotate-45 starting:translate-y-0 starting:rotate-0 group-data-[state=closed]/menu:translate-y-0 group-data-[state=closed]/menu:rotate-0'])} />
    </span>
  );
}

/** Burger menu below lg: it comes out from under the header with the same items as the desktop header. */
export default function MobileNav({ links, infoLinks, sell, user, identityUnknown, accountLinks, onLogout }: Props) {
  const pathname = usePathname();
  // Open "on this route": a pathname change closes the menu without setState in an effect.
  const [openPath, setOpenPath] = useState<string | null>(null);
  const open = openPath === pathname;
  const close = () => setOpenPath(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  // Where the header is now: an announcement may stand above it and the page may be scrolled a little.
  const [top, setTop] = useState(0);
  const onOpenChange = (next: boolean) => {
    if (next) setTop(trigger.current!.closest('header')!.getBoundingClientRect().top);
    setOpenPath(next ? pathname : null);
  };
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
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetTrigger asChild ref={trigger}>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-label={hasUnread ? 'Меню, є непрочитані' : 'Меню'}
          className={cn(BURGER, 'relative lg:hidden')}
        >
          <Stripes />
          <span>Меню</span>
          {hasUnread && <span data-testid="menu-unread-dot" aria-hidden="true" className="absolute right-1.5 top-1.5 size-2.5 rounded-full bg-destructive lg:hidden" />}
        </Button>
      </SheetTrigger>
      <Dialog.Portal>
        <Dialog.Overlay className={cn('fixed inset-0 z-50 bg-black/50 data-[state=closed]:opacity-0 starting:opacity-0', MOVE, LEAVE)} />
        {/* No taller than its content: a tap on the dimmed page below a short menu closes it. */}
        <Dialog.Content data-on-dark aria-describedby={undefined}
          onOpenAutoFocus={e => { e.preventDefault(); closeButton.current?.focus(); }}
          style={{ top, maxHeight: `calc(100dvh - ${top}px)` }}
          className={cn('group/menu fixed left-0 right-[var(--removed-body-scroll-bar-size,0px)] z-50 flex flex-col text-header-foreground outline-none', LEAVE)}>
          <SheetTitle className="sr-only">Меню</SheetTitle>
          <div data-testid="menu-bar" className="shrink-0 bg-header">
            <div className={HEADER_ROW}>
              <Link href="/" onClick={close} className={cn(LOGO_LINK, 'relative')}>
                <span className={cn('-translate-x-[150%] opacity-0 starting:translate-x-0 starting:opacity-100 group-data-[state=closed]/menu:translate-x-0 group-data-[state=closed]/menu:opacity-100', MOVE)}>
                  <LogoWords />
                </span>
                <Image src="/menu-car.webp" alt="" width={124} height={30} loading="eager"
                  className={cn('absolute inset-y-0 left-2.5 my-auto max-w-none starting:-translate-x-[150%] starting:opacity-0 group-data-[state=closed]/menu:-translate-x-[150%] group-data-[state=closed]/menu:opacity-0', MOVE)} />
              </Link>
              <SheetClose asChild ref={closeButton}>
                <Button type="button" variant="ghost" size="sm" aria-label="Закрити" className={BURGER}>
                  <Stripes cross />
                  {/* Keeps the width of the burger, so that the cross stands where the stripes were. */}
                  <span aria-hidden="true" className={cn('opacity-0 starting:opacity-100 group-data-[state=closed]/menu:opacity-100', MOVE)}>Меню</span>
                </Button>
              </SheetClose>
            </div>
          </div>
          {/* Clips the list, so that on its way it never covers the bar. */}
          <div className="flex min-h-0 flex-col overflow-clip">
            <nav aria-label="Мобільне меню"
                  className={cn('flex min-h-0 flex-col rounded-b-3xl border-b border-header-foreground/15 bg-header starting:-translate-y-full group-data-[state=closed]/menu:-translate-y-full', MOVE)}>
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
          </div>
        </Dialog.Content>
      </Dialog.Portal>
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
