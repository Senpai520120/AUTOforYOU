'use client';
import { usePathname } from 'next/navigation';
import { LayoutDashboard, LogOut } from 'lucide-react';
import SideNav, { SideNavButton, type SideNavGroup } from '@/components/layout/SideNav';
import Avatar from '@/components/ui/Avatar';
import { ownDisplayName } from '@/lib/avatar';
import { accountTypesWithProfile } from '@/lib/cabinet';
import { CABINET_HOME, cabinetMenu, currentHref, type CabinetItem } from '@/lib/cabinet-menu';
import { ACCOUNT_MENU_LABELS } from '@/lib/labels';
import { newRequestsCount } from '@/lib/plural';
import type { SiteSections } from '@/lib/sections';
import type { User } from '@/lib/types';
import type { UnreadCounts } from '@/lib/unread-counts';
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

interface Props {
  sections: SiteSections;
  /** null — not known yet. */
  user: User | null;
  unread: UnreadCounts;
  onLogout: () => void;
  collapsed?: boolean;
  /** Without it the panel does not fold. */
  onToggle?: () => void;
}

/** The sections of the cabinet as a panel: beside the pages of the cabinet and under the avatar on the others. */
export default function CabinetNav({ sections, user, unread, onLogout, collapsed = false, onToggle }: Props) {
  const pathname = usePathname();
  const groups: SideNavGroup[] = user ? [
    { id: 'home', items: [{ href: CABINET_HOME.href, label: CABINET_HOME.title, icon: CABINET_HOME.icon }] },
    ...cabinetMenu({ ...sections, user }, accountTypesWithProfile(user)).own
      .map(g => ({ id: g.id, title: g.title, items: g.items.map(i => navItem(i, unread)) })),
  ] : [];
  const name = user ? ownDisplayName(user) : '';

  return (
    <SideNav
      title={ACCOUNT_MENU_LABELS.dashboard}
      icon={LayoutDashboard}
      groups={groups}
      loading={!user}
      currentHref={currentHref(pathname, groups.flatMap(g => g.items.map(i => i.href)))}
      collapsed={collapsed}
      onToggle={onToggle}
      footer={user && (
        <>
          <div className="flex items-center gap-3 overflow-hidden px-2 py-1">
            <Avatar name={name} url={user.avatar_url} size={36} />
            <span className={cn('truncate text-sm transition-opacity duration-200 motion-reduce:transition-none', collapsed && 'opacity-0')}>
              {name || user.email}
            </span>
          </div>
          <SideNavButton icon={LogOut} label={ACCOUNT_MENU_LABELS.logout} collapsed={collapsed} onClick={onLogout} />
        </>
      )}
    />
  );
}
