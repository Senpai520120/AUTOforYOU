import { apiGet, apiPatch, apiPost } from '@/api/client';
import { ApiError } from '@/api/client';
import { API_URL } from '@/lib/config';
import type {
  AppNotification, NotificationSettings, PaginatedResponse, UnsubscribeState,
} from '@/lib/types';

export function getNotifications(page = 1) {
  return apiGet<PaginatedResponse<AppNotification>>(`/api/v1/notifications/?page=${page}`);
}

export function getUnreadCount() {
  return apiGet<{ unread_count: number }>('/api/v1/notifications/unread-count/');
}

export function markRead(id: number) {
  return apiPost<{ marked: number }>('/api/v1/notifications/mark-read/', { id });
}

export function markAllRead() {
  return apiPost<{ marked: number }>('/api/v1/notifications/mark-read/', { all: true });
}

export function getNotificationSettings() {
  return apiGet<NotificationSettings>('/api/v1/notifications/settings/');
}

export function patchNotificationSettings(data: {
  groups?: Partial<NotificationSettings['groups']>;
  quiet_hours?: Partial<NotificationSettings['quiet_hours']>;
}) {
  return apiPatch<NotificationSettings>('/api/v1/notifications/settings/', data);
}

/**
 * Unsubscribe via the signed link from the email (4.9). No session: cookies are not sent, CSRF is
 * not needed, Referer is not passed (the token is in the path). Any error — ApiError (400 «Недійсне
 * посилання»).
 */
export function unsubscribeByToken(token: string, action: 'unsubscribe' | 'resubscribe' = 'unsubscribe') {
  return unsubscribeRequest(token, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action }),
  });
}

/** What exactly the link turns off; it does not change the state. */
export function getUnsubscribeState(token: string) {
  return unsubscribeRequest(token, {});
}

async function unsubscribeRequest(token: string, init: RequestInit) {
  const res = await fetch(`${API_URL}/api/v1/notifications/unsubscribe/${encodeURIComponent(token)}/`, {
    ...init,
    credentials: 'omit',
    referrerPolicy: 'no-referrer',
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, data);
  return data as UnsubscribeState;
}
