'use client';
import { useAuth } from '@/lib/auth-context';
import { useCallback, useEffect, useState } from 'react';
import { getUnreadCount as getMsgUnread } from '@/api/messages';
import { getUnreadCount as getNotifUnread } from '@/api/notifications';
import { useVisibleInterval } from '@/lib/useVisibleInterval';
import { useC2C } from '@/components/c2c/C2CProvider';
import HeaderView from '@/components/layout/HeaderView';
import { accountTypesWithProfile } from '@/lib/cabinet';
import { useFeedUnseen } from '@/lib/useFeedUnseen';
import type { SiteSections } from '@/lib/sections';

export default function Header({ sections }: { sections: SiteSections }) {
  const { user, logout } = useAuth();
  const c2c = useC2C();
  // Messaging is closed (C2C disabled or seed mode, and there are no dialogs with masters) — no unread-count
  // polling.
  const chatOpen = c2c.social || sections.flags.directMasters;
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

  // Poll every 30 s; paused on a hidden tab, immediately on return.
  useVisibleInterval(loadCounts, 30000, !!user);

  const feedUnseen = useFeedUnseen(
    !!user && sections.flags.serviceFeed && accountTypesWithProfile(user).includes('master'));

  return (
    <HeaderView
      sections={sections}
      user={user}
      unreadMessages={msgUnread}
      unreadNotifications={notifUnread}
      feedUnseen={feedUnseen}
      onLogout={() => { void logout(); }}
    />
  );
}
