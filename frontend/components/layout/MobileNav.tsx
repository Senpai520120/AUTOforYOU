'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { Menu, X } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { ICON_STROKE } from '@/lib/utils';
import type { NavLink } from '@/components/layout/nav-links';

/** Account pages whose header icons are hidden on narrow screens. */
export interface AccountLink {
  href: string;
  label: string;
  unread: number;
}

interface Props {
  links: NavLink[];
  infoLinks: NavLink[];
  loggedIn: boolean;
  accountLinks: AccountLink[];
  onLogout: () => void;
}

/** Бургер-меню для екранів < md: кнопка + панель під шапкою (шапка має бути `relative`). */
export default function MobileNav({ links, infoLinks, loggedIn, accountLinks, onLogout }: Props) {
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
          {infoLinks.length > 0 && (
            <MenuGroup title="Інформація">
              {infoLinks.map(l => (
                <Link key={l.href} href={l.href} onClick={close} aria-current={isCurrent(l.href) ? 'page' : undefined} className={item}>{l.label}</Link>
              ))}
            </MenuGroup>
          )}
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
