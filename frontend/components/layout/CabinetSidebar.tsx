'use client';
import { useState } from 'react';
import { usePathname } from 'next/navigation';
import CabinetNav from '@/components/layout/CabinetNav';
import { useAuth } from '@/lib/auth-context';
import { hasSidebar, rememberSidebar } from '@/lib/cabinet-menu';
import type { SiteSections } from '@/lib/sections';
import { useUnreadCounts } from '@/lib/unread-counts';

/** The side panel of the cabinet on wide screens, on the right like the sheet; below lg the sheet «Меню» does its job. */
export default function CabinetSidebar({ sections, initialCollapsed }: { sections: SiteSections; initialCollapsed: boolean }) {
  const pathname = usePathname();
  const { user, loading, logout } = useAuth();
  const unread = useUnreadCounts();
  const [collapsed, setCollapsed] = useState(initialCollapsed);

  if (!hasSidebar(pathname) || (!loading && !user)) return null;

  return (
    <div className="hidden shrink-0 py-8 pr-4 lg:block">
      <div className="sticky top-4">
        <CabinetNav
          sections={sections}
          user={user}
          unread={unread}
          onLogout={() => { void logout(); }}
          collapsed={collapsed}
          onToggle={() => { rememberSidebar(!collapsed); setCollapsed(!collapsed); }}
        />
      </div>
    </div>
  );
}
