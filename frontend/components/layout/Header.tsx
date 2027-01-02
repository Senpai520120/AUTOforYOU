'use client';
import { useAuth } from '@/lib/auth-context';
import HeaderView from '@/components/layout/HeaderView';
import { useUnreadCounts } from '@/lib/unread-counts';
import type { SiteSections } from '@/lib/sections';

export default function Header({ sections }: { sections: SiteSections }) {
  const { user, logout, checkFailed } = useAuth();
  const unread = useUnreadCounts();

  return (
    <HeaderView
      sections={sections}
      user={user}
      identityUnknown={checkFailed}
      unreadMessages={unread.messages}
      unreadNotifications={unread.notifications}
      feedUnseen={unread.feed}
      onLogout={() => { void logout(); }}
    />
  );
}
