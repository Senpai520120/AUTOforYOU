'use client';
/**
 * A fallback exit when the online path to a request is unavailable (task 10.7):
 * contacts from SiteSettings (no hard-coding) and a «Спробувати ще раз» button.
 * Without contacts — an honest text without invented numbers and promises of a callback.
 */
import { useEffect, useState } from 'react';
import { fetchSiteSettings } from '@/lib/site-settings-client';
import { telegramBotUrl, telegramChannelUrl } from '@/lib/telegram-links';
import { Button } from '@/components/shadcn/button';
import type { SiteSettings } from '@/lib/types';

export const NO_CONTACT_TEXT = 'Зараз ми не можемо прийняти заявку онлайн. Спробуйте ще раз трохи пізніше.';

export interface ContactLink { key: string; label: string; href?: string }

/** Non-empty contacts in order: phone, manager, email, Telegram bot, channel. */
export function contactLinks(s: SiteSettings | null | undefined): ContactLink[] {
  if (!s) return [];
  const out: ContactLink[] = [];
  const phone = s.phone?.trim();
  if (phone) out.push({ key: 'phone', label: phone, href: `tel:${phone.replace(/[^\d+]/g, '')}` });
  const manager = s.manager_contact?.trim();
  if (manager) out.push({ key: 'manager', label: manager });
  const email = s.support_email?.trim();
  if (email) out.push({ key: 'email', label: email, href: `mailto:${email}` });
  const bot = telegramBotUrl(s);
  if (bot) out.push({ key: 'bot', label: `Telegram: @${bot.slice(bot.lastIndexOf('/') + 1)}`, href: bot });
  const channel = telegramChannelUrl(s);
  if (channel) out.push({ key: 'channel', label: 'Telegram-канал', href: channel });
  return out;
}

/** Loads the public settings when active=true (once per entry into the state). */
export function useFallbackSettings(active: boolean): SiteSettings | null {
  const [settings, setSettings] = useState<SiteSettings | null>(null);
  useEffect(() => {
    if (!active) return;
    let alive = true;
    fetchSiteSettings()
      .then((s) => { if (alive) setSettings(s); })
      .catch(() => { if (alive) setSettings(null); });
    return () => { alive = false; };
  }, [active]);
  return settings;
}

interface Props {
  settings: SiteSettings | null;
  /** Without onRetry there is no button (e.g. a contact under a calculation error). */
  onRetry?: () => void;
  retrying?: boolean;
}

/**
 * Only contacts (without the retry button and without the text about unavailability); null if there are no
 * contacts.
 */
export function ContactList({ settings, title = "Зв'яжіться з нами напряму:" }: { settings: SiteSettings | null; title?: string }) {
  const links = contactLinks(settings);
  if (links.length === 0) return null;
  return (
    <div data-testid="fallback-contact">
      <p className="text-sm text-foreground">{title}</p>
      <ul className="mt-1 space-y-1 text-sm">
        {links.map((l) => (
          <li key={l.key}>
            {l.href ? (
              <a href={l.href} className="text-link underline underline-offset-4"
                {...(l.href.startsWith('https:') ? { target: '_blank', rel: 'noopener noreferrer' } : {})}>
                {l.label}
              </a>
            ) : (
              <span className="text-foreground">{l.label}</span>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function FallbackContact({ settings, onRetry, retrying = false }: Props) {
  const links = contactLinks(settings);
  return (
    <div className="mt-3">
      {links.length > 0 ? (
        <ContactList settings={settings} />
      ) : (
        <p data-testid="fallback-no-contact" className="text-sm text-foreground">{NO_CONTACT_TEXT}</p>
      )}
      {onRetry && (
        <Button type="button" variant="outline" onClick={onRetry} disabled={retrying} aria-busy={retrying} className="mt-3 font-medium">
          {retrying ? 'Завантажую…' : 'Спробувати ще раз'}
        </Button>
      )}
    </div>
  );
}
