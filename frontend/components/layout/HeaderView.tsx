'use client';
import Link from 'next/link';
import type { ComponentProps } from 'react';
import { usePathname } from 'next/navigation';
import { Heart, MessageSquare, type LucideIcon } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import AccountPanel from '@/components/layout/AccountPanel';
import DesktopNav from '@/components/layout/DesktopNav';
import MobileNav, { HEADER_ROW, LOGO_LINK, LogoWords } from '@/components/layout/MobileNav';
import { accountLinks, mainLinks, moreLinks } from '@/components/layout/nav-links';
import Avatar from '@/components/ui/Avatar';
import CountBadge from '@/components/ui/CountBadge';
import { ownDisplayName } from '@/lib/avatar';
import { accountTypesWithProfile } from '@/lib/cabinet';
import { hasSidebar } from '@/lib/cabinet-menu';
import { newRequestsCount } from '@/lib/plural';
import { ACCOUNT_MENU_LABELS, SELL_LABEL } from '@/lib/labels';
import { isSectionVisible, type SiteSections } from '@/lib/sections';
import { setSidebarHidden, SIDEBAR_ID, useSidebarHidden } from '@/lib/sidebar-state';
import type { User } from '@/lib/types';
import { cn, ICON_STROKE } from '@/lib/utils';

export interface HeaderViewProps {
  sections: SiteSections;
  user: User | null;
  /** The sign-in check failed: this may be a signed-in person, so nothing offers to sign in. */
  identityUnknown?: boolean;
  unreadMessages: number;
  unreadNotifications: number;
  feedUnseen?: number;
  onLogout: () => void;
}

/** An icon-only shortcut; its name is read by screen readers. */
function IconLink({ href, label, icon: Icon, unread = 0 }: { href: string; label: string; icon: LucideIcon; unread?: number }) {
  return (
    <Link href={href} aria-label={label} title={label}
      className="relative hidden lg:inline-flex items-center justify-center min-w-11 min-h-11 hover:text-accent transition-colors">
      <Icon className="size-5" strokeWidth={ICON_STROKE} aria-hidden="true" />
      {unread > 0 && <CountBadge count={unread} className="absolute -top-1 -right-1" />}
    </Link>
  );
}

/** The avatar on wide screens: it shows and hides the panel of the cabinet. */
function PanelButton(props: ComponentProps<typeof Button>) {
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={ACCOUNT_MENU_LABELS.trigger}
      title={ACCOUNT_MENU_LABELS.trigger}
      className="relative hidden lg:inline-flex min-h-11 min-w-11 text-header-foreground hover:bg-header-foreground/10 hover:text-header-foreground focus-visible:ring-header-foreground"
      {...props}
    />
  );
}

/** Header markup without data fetching, so that Storybook can show every state. */
export default function HeaderView({ sections, user, identityUnknown = false, unreadMessages, unreadNotifications, feedUnseen = 0, onLogout }: HeaderViewProps) {
  const pathname = usePathname();
  const sidebarHidden = useSidebarHidden();
  const context = { ...sections, user };
  const navLinks = mainLinks(context);
  const more = moreLinks(context);
  const sell = isSectionVisible('/local/new', context);
  const unreadBy: Record<string, number> = {
    '/me/notifications': unreadNotifications, '/me/messages': unreadMessages, '/me/master-requests/feed': feedUnseen,
  };
  const account = user ? accountLinks(context, accountTypesWithProfile(user)).map(l => ({
    ...l,
    unread: unreadBy[l.href] ?? 0,
    unreadText: l.href === '/me/master-requests/feed' ? newRequestsCount(feedUnseen) : undefined,
  })) : [];
  const unreadTotal = account.reduce((sum, l) => sum + l.unread, 0);

  const avatar = user && (
    <>
      <Avatar name={ownDisplayName(user)} url={user.avatar_url} size={32} eager />
      {unreadTotal > 0 && <CountBadge count={unreadTotal} className="absolute -top-1 -right-1" />}
    </>
  );

  return (
    <header data-on-dark className="relative bg-header text-header-foreground">
      <div data-testid="header-row" className={HEADER_ROW}>
        <Link href="/" className={cn(LOGO_LINK, 'transition-colors hover:bg-header-foreground/10')}>
          <LogoWords />
        </Link>

        <DesktopNav links={navLinks} more={more} />

        <div className="flex items-center gap-2 text-sm min-w-0">
          {sell && (
            <Button asChild variant="outline" size="sm"
              className="hidden sm:inline-flex min-h-11 border-header-foreground/40 bg-transparent text-header-foreground hover:bg-header-foreground/10 hover:text-header-foreground focus-visible:ring-header-foreground shrink-0">
              <Link href="/local/new" data-testid="header-sell">{SELL_LABEL}</Link>
            </Button>
          )}
          {user ? (
            <>
              {isSectionVisible('/me/favorites', context) && <IconLink href="/me/favorites" label={ACCOUNT_MENU_LABELS.favorites} icon={Heart} />}
              {isSectionVisible('/me/messages', context) && (
                <IconLink href="/me/messages" label={ACCOUNT_MENU_LABELS.messages} icon={MessageSquare} unread={unreadMessages} />
              )}
              <Link href="/me" aria-label="Мій кабінет"
                className="inline-flex size-11 shrink-0 items-center justify-center rounded-full lg:hidden">
                <Avatar name={ownDisplayName(user)} url={user.avatar_url} size={32} eager />
              </Link>
              {/* Beside the pages of the cabinet the panel is there already: the avatar hides and shows it. */}
              {hasSidebar(pathname) ? (
                <PanelButton aria-expanded={!sidebarHidden} aria-controls={SIDEBAR_ID} onClick={() => setSidebarHidden(!sidebarHidden)}>
                  {avatar}
                </PanelButton>
              ) : (
                <AccountPanel sections={sections} user={user} onLogout={onLogout}
                  unread={{ messages: unreadMessages, notifications: unreadNotifications, feed: feedUnseen }}>
                  <PanelButton>{avatar}</PanelButton>
                </AccountPanel>
              )}
            </>
          ) : !identityUnknown && (
            <>
              <Link href="/login" className="hidden sm:inline-flex items-center min-h-11 px-1 hover:text-accent transition-colors">Увійти</Link>
              <Link href="/register" className="hidden sm:inline-flex items-center min-h-11 px-1 hover:text-accent transition-colors">Реєстрація</Link>
            </>
          )}
          <MobileNav links={navLinks} infoLinks={more} sell={sell} user={user} identityUnknown={identityUnknown} accountLinks={account} onLogout={onLogout} />
        </div>
      </div>
    </header>
  );
}
