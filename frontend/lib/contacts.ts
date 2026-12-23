import type { SiteSettings } from '@/lib/types';
import { ownerTitle } from '@/lib/site-settings';
import { telegramBotUrl, telegramChannelUrl } from '@/lib/telegram-links';

export interface ContactLine {
  label: string;
  text: string;
  href?: string;
}

export interface Contacts {
  channels: ContactLine[];
  requisites: ContactLine[];
}

const lines = (items: (ContactLine | false)[]) => items.filter((x): x is ContactLine => !!x && !!x.text.trim());

/** Contacts and requisites for /contacts, from the public site settings only; empty fields are left out. */
export function getContacts(s: SiteSettings | null): Contacts {
  if (!s) return { channels: [], requisites: [] };
  const channel = telegramChannelUrl(s);
  const bot = telegramBotUrl(s);
  return {
    channels: lines([
      { label: 'Телефон', text: s.phone ?? '', href: `tel:${(s.phone ?? '').replace(/[^\d+]/g, '')}` },
      { label: 'Email', text: s.support_email ?? '', href: `mailto:${s.support_email}` },
      { label: 'Email щодо персональних даних', text: s.privacy_email ?? '', href: `mailto:${s.privacy_email}` },
      !!channel && { label: 'Telegram-канал', text: channel.replace('https://', ''), href: channel },
      !!bot && { label: 'Telegram-бот', text: bot.replace('https://', ''), href: bot },
      !!s.viber_url && { label: 'Viber', text: 'Написати у Viber', href: s.viber_url },
    ]),
    requisites: lines([
      { label: 'Власник', text: ownerTitle(s) },
      { label: 'ЄДРПОУ / РНОКПП', text: s.owner_code ?? '' },
      { label: 'Адреса', text: s.owner_address ?? '' },
    ]),
  };
}
