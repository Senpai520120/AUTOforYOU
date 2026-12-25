import { ApiError, apiFetch, apiPost } from './client';

export interface TelegramLink {
  configured: boolean;
  bot_username: string | null;
  token: string | null;
  expires_at: string | null;
  link: string | null;
  note: string | null;
}

export const telegramApi = {
  /** Staff and an account that already has a Telegram must send the password: without it the answer is 400. */
  link: (password?: string) =>
    apiPost<TelegramLink>('/api/v1/telegram/link-token/', password === undefined ? undefined : { password }),
  unlink: (password: string) =>
    apiFetch('/api/v1/telegram/link/', { method: 'DELETE', body: JSON.stringify({ password }) }),
};

/** The server's text about the password, or null when the error is about something else. */
export function passwordRefusal(err: unknown): string | null {
  if (!(err instanceof ApiError) || err.status !== 400) return null;
  const text = (err.data as { password?: unknown } | null)?.password;
  return Array.isArray(text) ? text.join(' ') : null;
}
