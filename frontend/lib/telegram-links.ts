import type { SiteSettings } from '@/lib/types';

type TelegramSettings = Partial<Pick<SiteSettings, 'telegram_channel_url' | 'telegram_bot_username'>> | null;

/** Channel link from the site settings; anything that is not a t.me address is ignored. */
export function telegramChannelUrl(s: TelegramSettings): string {
  const url = s?.telegram_channel_url?.trim() ?? '';
  return /^https:\/\/t\.me\//.test(url) ? url : '';
}

/** Bot link; the admin may type the name with a leading @. */
export function telegramBotUrl(s: TelegramSettings): string {
  const name = s?.telegram_bot_username?.trim().replace(/^@/, '');
  return name && /^\w+$/.test(name) ? `https://t.me/${name}` : '';
}
