'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Menu, X } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { ICON_STROKE } from '@/lib/utils';
import type { C2CFlags } from '@/lib/c2c-flags';
import { CATALOG_LABEL, LANDING_INDEX_LABEL } from '@/lib/labels';

export interface NavLink {
  href: string;
  label: string;
  /** Додатковий клас (акцент для розділу каталогу). */
  className?: string;
}

/** Account pages whose header icons are hidden on narrow screens. */
export interface AccountLink {
  href: string;
  label: string;
  unread: number;
}

interface NavUser {
  role?: string;
  is_admin_role?: boolean;
}

/**
 * Єдиний список посилань навігації: ним користуються і десктопна nav, і бургер-панель.
 * Умови (прапорець C2C, роль) — в одному місці.
 */
export function getNavLinks(user: NavUser | null, c2c: Pick<C2CFlags, 'enabled'>, hasLandings = false): NavLink[] {
  const links: NavLink[] = [];
  if (c2c.enabled) links.push({ href: '/ua', label: CATALOG_LABEL, className: 'text-accent' });
  // /prigon — лише коли є опубліковані сторінки: без 404 і порожнього індексу.
  if (hasLandings) links.push({ href: '/prigon', label: LANDING_INDEX_LABEL });
  // The calculator is the header's primary button (PRIMARY_CTA_LABEL), not a second link to the same page.
  // role приходить із сервера й клієнтом не змінюється; реальний доступ перевіряє API (403).
  if (user && (user.role === 'broker' || user.is_admin_role)) links.push({ href: '/broker/leads', label: 'Заявки' });
  return links;
}

interface Props {
  links: NavLink[];
  loggedIn: boolean;
  accountLinks: AccountLink[];
  onLogout: () => void;
}

/** Бургер-меню для екранів < md: кнопка + панель під шапкою (шапка має бути `relative`). */
export default function MobileNav({ links, loggedIn, accountLinks, onLogout }: Props) {
  const pathname = usePathname();
  const panelId = useId();
  // Відкрито «на цьому маршруті»: зміна pathname закриває меню без setState в ефекті.
  const [openPath, setOpenPath] = useState<string | null>(null);
  const open = openPath === pathname;
  const close = () => setOpenPath(null);
  const hasUnread = loggedIn && accountLinks.some(l => l.unread > 0);
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { setOpenPath(null); triggerRef.current?.focus(); } };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open]);

  const item = 'flex items-center min-h-11 px-4 py-3 text-sm font-medium hover:bg-header-foreground/10 transition-colors aria-[current=page]:bg-header-foreground/10';
  const isCurrent = (href: string) => pathname === href || pathname.startsWith(`${href}/`);

  return (
    <>
      <Button
        ref={triggerRef}
        type="button"
        variant="ghost"
        size="icon"
        aria-label={hasUnread ? 'Меню, є непрочитані' : 'Меню'}
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpenPath(open ? null : pathname)}
        className="relative md:hidden shrink-0 text-header-foreground hover:bg-header-foreground/10 hover:text-header-foreground focus-visible:ring-header-foreground"
      >
        {open
          ? <X className="size-6" strokeWidth={ICON_STROKE} aria-hidden="true" />
          : <Menu className="size-6" strokeWidth={ICON_STROKE} aria-hidden="true" />}
        {hasUnread && <span data-testid="menu-unread-dot" aria-hidden="true" className="absolute right-1.5 top-1.5 size-2.5 rounded-full bg-destructive sm:hidden" />}
      </Button>
      <div
        id={panelId}
        hidden={!open}
        className="md:hidden absolute left-0 right-0 top-full z-40 bg-header text-header-foreground border-t border-header-foreground/20 shadow-lg"
      >
        <nav aria-label="Мобільне меню" className="flex flex-col py-1">
          {/* One column, groups with captions, no icons on any item (10.36 item 6). */}
          {links.length > 0 && (
            <MenuGroup title="Каталог">
              {links.map(l => (
                <Link key={l.href} href={l.href} onClick={close} aria-current={isCurrent(l.href) ? 'page' : undefined}
                  className={`${item} ${l.className ?? ''}`}>{l.label}</Link>
              ))}
            </MenuGroup>
          )}
          <MenuGroup title="Кабінет">
            {loggedIn ? (
              <>
                <Link href="/me" onClick={close} aria-current={isCurrent('/me') ? 'page' : undefined} className={item}>Кабінет</Link>
                {accountLinks.map(l => (
                  <Link key={l.href} href={l.href} onClick={close} aria-current={isCurrent(l.href) ? 'page' : undefined} className={`${item} justify-between sm:hidden`}>
                    {l.label}
                    {l.unread > 0 && (
                      <span className="rounded-full bg-destructive px-2 text-xs text-destructive-foreground">{l.unread > 9 ? '9+' : l.unread}</span>
                    )}
                  </Link>
                ))}
                <button type="button" onClick={() => { close(); onLogout(); }} className={`${item} text-left`}>Вийти</button>
              </>
            ) : (
              <>
                <Link href="/login" onClick={close} className={item}>Увійти</Link>
                <Link href="/register" onClick={close} className={item}>Реєстрація</Link>
              </>
            )}
          </MenuGroup>
          <MenuGroup title="Інформація">
            <Link href="/how-it-works" onClick={close} aria-current={isCurrent('/how-it-works') ? 'page' : undefined} className={item}>Як працює пригон</Link>
            <Link href="/about" onClick={close} aria-current={isCurrent('/about') ? 'page' : undefined} className={item}>Про нас</Link>
          </MenuGroup>
        </nav>
      </div>
    </>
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
