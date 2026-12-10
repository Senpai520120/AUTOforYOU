import { getSiteConfig } from '@/lib/site-config';
import { ownerTitle, partnerPhrase } from '@/lib/site-settings';
import { getAbout } from '@/lib/about';
import { isHowItWorksPublished } from '@/lib/content';
import { hasLandings } from '@/lib/landings';
import { CATALOG_LABEL, TELEGRAM_BOT_LABEL, TELEGRAM_CHANNEL_LABEL } from '@/lib/labels';
import { flagsFromSettings, footerColumns, visibleSections } from '@/lib/sections';
import FooterView, { type FooterTelegramLink } from './FooterView';

/** Серверний підвал: реквізити з налаштувань сайту; при недоступному API — без них. */
export default async function Footer() {
  const [s, trustPages, landings] = await Promise.all([
    getSiteConfig(60), isHowItWorksPublished(), hasLandings(),
  ]);
  const hasAbout = !!s?.about_text?.trim();
  // Видимість посилань і колонки — lib/sections.ts (13.11, 13.13).
  const columns = footerColumns(
    visibleSections(flagsFromSettings(s), null, { landings, howItWorks: trustPages, about: hasAbout }),
  );
  const owner = ownerTitle(s);
  const tgUrl = s?.telegram_channel_url && /^https:\/\/t\.me\//.test(s.telegram_channel_url) ? s.telegram_channel_url : '';
  const botUrl = s?.telegram_bot_username ? `https://t.me/${s.telegram_bot_username}` : '';
  const telegram: FooterTelegramLink[] = [
    ...(botUrl ? [{ id: 'bot' as const, label: TELEGRAM_BOT_LABEL, href: botUrl }] : []),
    ...(tgUrl ? [{ id: 'channel' as const, label: TELEGRAM_CHANNEL_LABEL, href: tgUrl }] : []),
  ];
  const contacts = [s?.support_email, s?.phone, s?.owner_address].filter(Boolean) as string[];
  const requisites = [
    ...(owner ? [`${owner}${s?.owner_code ? `, код ${s.owner_code}` : ''}`] : []),
    ...contacts,
  ];

  return (
    <FooterView
      columns={columns}
      requisites={requisites}
      telegram={telegram}
      tagline={`Авто з аукціонів США під ключ${s?.c2c_enabled === true ? ` · ${CATALOG_LABEL}` : ''}`}
      partnerText={partnerPhrase(s?.partner_name)}
    />
  );
}
