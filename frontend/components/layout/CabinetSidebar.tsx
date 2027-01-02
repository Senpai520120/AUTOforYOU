'use client';
import { useEffect } from 'react';
import { usePathname } from 'next/navigation';
import CabinetNav from '@/components/layout/CabinetNav';
import { useAuth } from '@/lib/auth-context';
import { hasSidebar } from '@/lib/cabinet-menu';
import type { SiteSections } from '@/lib/sections';
import { setSidebarCollapsed, setSidebarHidden, SIDEBAR_ID, useSidebarCollapsed, useSidebarHidden } from '@/lib/sidebar-state';
import { useUnreadCounts } from '@/lib/unread-counts';
import { cn } from '@/lib/utils';

/** The side panel of the cabinet on wide screens, on the right like the sheet; below lg the sheet «Меню» does its job. */
export default function CabinetSidebar({ sections, initialCollapsed }: { sections: SiteSections; initialCollapsed: boolean }) {
  const pathname = usePathname();
  const { user, loading, logout } = useAuth();
  const unread = useUnreadCounts();
  const collapsed = useSidebarCollapsed(initialCollapsed);
  const hidden = useSidebarHidden();
  const onCabinet = hasSidebar(pathname);
  useEffect(() => { if (!onCabinet) setSidebarHidden(false); }, [onCabinet]);

  if (!onCabinet || (!loading && !user)) return null;

  return (
    <div id={SIDEBAR_ID} className={cn('hidden shrink-0 py-8 pr-4', !hidden && 'lg:block')}>
      <div className="sticky top-4">
        <CabinetNav
          sections={sections}
          user={user}
          unread={unread}
          onLogout={() => { void logout(); }}
          collapsed={collapsed}
          onToggle={() => setSidebarCollapsed(!collapsed)}
        />
      </div>
    </div>
  );
}
