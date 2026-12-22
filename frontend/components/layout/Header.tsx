'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useAuth } from '@/lib/auth-context';
import { useCallback, useEffect, useState } from 'react';
import { getUnreadCount as getMsgUnread } from '@/api/messages';
import { getUnreadCount as getNotifUnread } from '@/api/notifications';
import { useVisibleInterval } from '@/lib/useVisibleInterval';
import { useC2C } from '@/components/c2c/C2CProvider';
import { PRIMARY_CTA_LABEL } from '@/lib/labels';
import { Bell, CircleUser, MessageSquare } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { ICON_STROKE } from '@/lib/utils';
import MobileNav, { type AccountLink } from '@/components/layout/MobileNav';
import { INFO_LINKS, NAV_LINKS } from '@/components/layout/nav-links';
import { visibleLinks, type SiteSections } from '@/lib/sections';
import IconNav from '@/components/layout/IconNav';

export default function Header({ sections }: { sections: SiteSections }) {
  const { user, logout } = useAuth();
  const c2c = useC2C();
  // One calculator action per view: the home hero has its own, and /calculator is the action itself.
  const pathname = usePathname();
  const showPrimaryCta = pathname !== '/' && pathname !== '/calculator';
  // Переписка закрита (C2C вимкнено або «засів») — іконки й опитування messages/unread-count немає.
  const chatOpen = c2c.social;
  const [msgUnread, setMsgUnread] = useState(0);
  const [notifUnread, setNotifUnread] = useState(0);

  const loadCounts = useCallback(() => {
    if (chatOpen) getMsgUnread().then(d => setMsgUnread(d.unread_count)).catch(() => {});
    getNotifUnread().then(d => setNotifUnread(d.unread_count)).catch(() => {});
  }, [chatOpen]);

  useEffect(() => {
    if (!user) { setMsgUnread(0); setNotifUnread(0); return; }
    if (!chatOpen) setMsgUnread(0);
    loadCounts();
  }, [user, chatOpen, loadCounts]);

  // Опит кожні 30 с; на прихованій вкладці пауза, при поверненні — одразу.
  useVisibleInterval(loadCounts, 30000, !!user);

  const context = { ...sections, user };
  const navLinks = visibleLinks(NAV_LINKS, context);
  // Below sm the icons do not fit next to the logo and the primary button: the burger carries them (13.6).
  const accountLinks: AccountLink[] = [
    { href: '/me/notifications', label: 'Сповіщення', unread: notifUnread },
    ...(chatOpen ? [{ href: '/me/messages', label: 'Повідомлення', unread: msgUnread }] : []),
  ];
  const handleLogout = () => { void logout(); };

  return (
    <header data-on-dark className="relative bg-header text-header-foreground">
      <div data-testid="header-row" className="max-w-7xl mx-auto px-4 py-2 flex items-center justify-between gap-x-3">
        <Link href="/" className="flex items-center gap-2 min-h-11 font-medium text-xl shrink-0">
          <span className="text-accent">AUTO</span>
          <span>forYOU</span>
        </Link>

        <IconNav links={navLinks} />

        <div className="flex items-center gap-3 text-sm min-w-0">
          {showPrimaryCta && <Button
            asChild
            size="sm"
            className="min-h-11 bg-accent text-accent-foreground hover:bg-accent/90 focus-visible:ring-header-foreground text-xs font-medium shrink-0"
          >
            <Link href="/calculator" data-testid="header-primary-cta">{PRIMARY_CTA_LABEL}</Link>
          </Button>}
          {user ? (
            <>
              {/* Notifications bell */}
              <Link href="/me/notifications" className="relative hidden sm:inline-flex items-center justify-center min-w-11 min-h-11 hover:text-accent transition-colors" aria-label="Сповіщення">
                <Bell className="size-5" strokeWidth={ICON_STROKE} aria-hidden="true" />
                {notifUnread > 0 && (
                  <span className="absolute -top-1 -right-1 bg-destructive text-destructive-foreground text-xs font-medium rounded-full min-w-4 min-h-4 px-0.5 flex items-center justify-center leading-none">
                    {notifUnread > 9 ? '9+' : notifUnread}
                  </span>
                )}
              </Link>
              {/* Chat icon */}
              {chatOpen && <Link href="/me/messages" className="relative hidden sm:inline-flex items-center justify-center min-w-11 min-h-11 hover:text-accent transition-colors" aria-label="Повідомлення">
                <MessageSquare className="size-5" strokeWidth={ICON_STROKE} aria-hidden="true" />
                {msgUnread > 0 && (
                  <span className="absolute -top-1 -right-1 bg-destructive text-destructive-foreground text-xs font-medium rounded-full min-w-4 min-h-4 px-0.5 flex items-center justify-center leading-none">
                    {msgUnread > 9 ? '9+' : msgUnread}
                  </span>
                )}
              </Link>}
              {/* Named by where it leads, with the account as a hint: a bare login looked like plain text. */}
              <Link href="/me" title={user.email} className="hover:text-accent transition-colors hidden sm:inline-flex items-center gap-1.5 min-h-11 min-w-0">
                <CircleUser className="size-5 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
                Кабінет
              </Link>
              <Button
                variant="ghost"
                size="sm"
                onClick={handleLogout}
                className="hidden sm:inline-flex min-h-11 bg-header-foreground/15 text-header-foreground hover:bg-header-foreground/25 hover:text-header-foreground focus-visible:ring-header-foreground focus-visible:border-header-foreground text-xs shrink-0"
              >
                Вийти
              </Button>
            </>
          ) : (
            <>
              <Link href="/login" className="hidden sm:inline-flex items-center min-h-11 px-1 hover:text-accent transition-colors">Увійти</Link>
              <Link href="/register" className="hidden sm:inline-flex items-center min-h-11 px-1 hover:text-accent transition-colors">Реєстрація</Link>
            </>
          )}
          <MobileNav links={navLinks} infoLinks={visibleLinks(INFO_LINKS, context)} loggedIn={!!user} accountLinks={accountLinks} onLogout={handleLogout} />
        </div>
      </div>
    </header>
  );
}
