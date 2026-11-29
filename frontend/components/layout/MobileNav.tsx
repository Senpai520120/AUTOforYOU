'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useId, useState } from 'react';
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
  // Калькулятор у десктопній nav не дублюємо: його веде лайм-кнопка «Порахувати» (13.2).
  // У бургері він є окремим пунктом (див. MobileNav).
  // role приходить із сервера й клієнтом не змінюється; реальний доступ перевіряє API (403).
  if (user && (user.role === 'broker' || user.is_admin_role)) links.push({ href: '/broker/leads', label: 'Заявки' });
  return links;
}

export interface AccountLink {
  href: string;
  label: string;
  /** Лічильник непрочитаного; 0 — не показується. */
  badge?: number;
}

interface Props {
  links: NavLink[];
  loggedIn: boolean;
  onLogout: () => void;
  /** Пункти, які на < sm прибрані з рядка шапки (сповіщення, повідомлення), 13.6. */
  accountLinks?: AccountLink[];
}

/** Бургер-меню для екранів < md: кнопка + панель під шапкою (шапка має бути `relative`). */
export default function MobileNav({ links, loggedIn, onLogout, accountLinks = [] }: Props) {
  const pathname = usePathname();
  const panelId = useId();
  // Відкрито «на цьому маршруті»: зміна pathname закриває меню без setState в ефекті.
  const [openPath, setOpenPath] = useState<string | null>(null);
  const open = openPath === pathname;
  const close = () => setOpenPath(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpenPath(null); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open]);

  const item = 'flex items-center min-h-11 px-4 py-3 text-sm font-medium hover:bg-header-foreground/10 transition-colors';

  return (
    <>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        aria-label="Меню"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpenPath(open ? null : pathname)}
        className="md:hidden shrink-0 text-header-foreground hover:bg-header-foreground/10 hover:text-header-foreground focus-visible:ring-header-foreground"
      >
        {open
          ? <X className="size-6" strokeWidth={ICON_STROKE} aria-hidden="true" />
          : <Menu className="size-6" strokeWidth={ICON_STROKE} aria-hidden="true" />}
      </Button>
      <div
        id={panelId}
        hidden={!open}
        className="md:hidden absolute left-0 right-0 top-full z-40 bg-header text-header-foreground border-t border-header-foreground/20 shadow-lg"
      >
        <nav aria-label="Мобільне меню" className="flex flex-col py-1">
          <Link href="/calculator" onClick={close} className={item}>Калькулятор</Link>
          {links.map(l => (
            <Link key={l.href} href={l.href} onClick={close} className={`${item} ${l.className ?? ''}`}>{l.label}</Link>
          ))}
          {loggedIn ? (
            <>
              {accountLinks.map(l => (
                <Link key={l.href} href={l.href} onClick={close} className={`${item} sm:hidden`}>
                  {l.label}{l.badge ? ` (${l.badge > 9 ? '9+' : l.badge})` : ''}
                </Link>
              ))}
              <Link href="/me" onClick={close} className={item}>Кабінет</Link>
              <button type="button" onClick={() => { close(); onLogout(); }} className={`${item} text-left`}>Вийти</button>
            </>
          ) : (
            <>
              <Link href="/login" onClick={close} className={`${item} sm:hidden`}>Увійти</Link>
              <Link href="/register" onClick={close} className={`${item} sm:hidden`}>Реєстрація</Link>
            </>
          )}
        </nav>
      </div>
    </>
  );
}
