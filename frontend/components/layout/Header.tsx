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
  // Переписка закрита (C2C вимкнено або «засів», і немає діалогів із майстрами) — опитування unread-count немає.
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

  // Опит кожні 30 с; на прихованій вкладці пауза, при поверненні — одразу.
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
