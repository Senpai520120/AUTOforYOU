'use client';
import { useState } from 'react';
import { usePathname } from 'next/navigation';
import { LayoutDashboard, LogOut } from 'lucide-react';
import SideNav, { SideNavButton, type SideNavGroup } from '@/components/layout/SideNav';
import Avatar from '@/components/ui/Avatar';
import { useAuth } from '@/lib/auth-context';
import { ownDisplayName } from '@/lib/avatar';
import { accountTypesWithProfile } from '@/lib/cabinet';
import { CABINET_HOME, cabinetMenu, currentHref, hasSidebar, rememberSidebar, type CabinetItem } from '@/lib/cabinet-menu';
import { ACCOUNT_MENU_LABELS } from '@/lib/labels';
import { newRequestsCount } from '@/lib/plural';
import type { SiteSections } from '@/lib/sections';
import { useUnreadCounts, type UnreadCounts } from '@/lib/unread-counts';
import { cn } from '@/lib/utils';

const navItem = (item: CabinetItem, unread: UnreadCounts) => {
  const count = item.badge ? unread[item.badge] : 0;
  return {
    href: item.href,
    label: item.title,
    icon: item.icon,
    external: item.external,
    count,
    countText: item.badge === 'feed' ? newRequestsCount(count) : undefined,
  };
};

/** The side panel of the cabinet on wide screens, on the right like the sheet; below lg the sheet «Меню» does its job. */
export default function CabinetSidebar({ sections, initialCollapsed }: { sections: SiteSections; initialCollapsed: boolean }) {
  const pathname = usePathname();
  const { user, loading, logout } = useAuth();
  const unread = useUnreadCounts();
  const [collapsed, setCollapsed] = useState(initialCollapsed);

  if (!hasSidebar(pathname) || (!loading && !user)) return null;

  const groups: SideNavGroup[] = user ? [
    { id: 'home', items: [{ href: CABINET_HOME.href, label: CABINET_HOME.title, icon: CABINET_HOME.icon }] },
    ...cabinetMenu({ ...sections, user }, accountTypesWithProfile(user)).own
      .map(g => ({ id: g.id, title: g.title, items: g.items.map(i => navItem(i, unread)) })),
  ] : [];
  const name = user ? ownDisplayName(user) : '';

  return (
    <div className="hidden shrink-0 py-8 pr-4 lg:block">
      <div className="sticky top-4">
        <SideNav
          title={ACCOUNT_MENU_LABELS.dashboard}
          icon={LayoutDashboard}
          groups={groups}
          loading={!user}
          currentHref={currentHref(pathname, groups.flatMap(g => g.items.map(i => i.href)))}
          collapsed={collapsed}
          onToggle={() => { rememberSidebar(!collapsed); setCollapsed(!collapsed); }}
          footer={user && (
            <>
              <div className="flex items-center gap-3 overflow-hidden px-2 py-1">
                <Avatar name={name} url={user.avatar_url} size={36} />
                <span className={cn('truncate text-sm transition-opacity duration-200 motion-reduce:transition-none', collapsed && 'opacity-0')}>
                  {name || user.email}
                </span>
              </div>
              <SideNavButton icon={LogOut} label={ACCOUNT_MENU_LABELS.logout} collapsed={collapsed} onClick={() => { void logout(); }} />
            </>
          )}
        />
      </div>
    </div>
  );
}
