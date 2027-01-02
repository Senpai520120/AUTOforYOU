'use client';
import { useCallback, useEffect, useState } from 'react';
import { getUnreadCount as getMsgUnread } from '@/api/messages';
import { getUnreadCount as getNotifUnread } from '@/api/notifications';
import { useC2C } from '@/components/c2c/C2CProvider';
import { useAuth } from '@/lib/auth-context';
import { accountTypesWithProfile } from '@/lib/cabinet';
import type { SiteSections } from '@/lib/sections';
import { publishUnreadCounts } from '@/lib/unread-counts';
import { useFeedUnseen } from '@/lib/useFeedUnseen';
import { useVisibleInterval } from '@/lib/useVisibleInterval';

/** The one place that asks the API for the counters; the header and the cabinet read what it publishes. */
export default function UnreadCountsPoller({ sections }: { sections: SiteSections }) {
  const { user } = useAuth();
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

  useEffect(() => { if (user) loadCounts(); }, [user, loadCounts]);

  // Poll every 30 s; paused on a hidden tab, immediately on return.
  useVisibleInterval(loadCounts, 30000, !!user);

  const feedUnseen = useFeedUnseen(
    !!user && sections.flags.serviceFeed && accountTypesWithProfile(user).includes('master'));

  // What was fetched for a person who has left, or for a chat that has closed, is not shown.
  const messages = user && chatOpen ? msgUnread : 0;
  const notifications = user ? notifUnread : 0;
  useEffect(() => {
    publishUnreadCounts({ messages, notifications, feed: feedUnseen });
  }, [messages, notifications, feedUnseen]);

  return null;
}
