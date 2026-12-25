import FooterView, { type FooterColumn } from '@/components/layout/FooterView';
import {
  ABOUT_LABEL, BLOG_LABEL, CALCULATOR_LABEL, CASES_LABEL, CATALOG_LABEL, CONTACTS_LABEL, CUSTOMS_LABEL, DEALER_APPLY_LABEL, FAQ_LABEL, HOW_IT_WORKS_LABEL, LANDING_INDEX_LABEL, PRICES_LABEL, SELL_LABEL, SERVICES_LABEL,
} from '@/lib/labels';
import { visibleLinks } from '@/lib/sections';
import { getSiteSections } from '@/lib/sections.server';
import { getSiteConfig } from '@/lib/site-config';
import { ownerTitle, partnerPhrase } from '@/lib/site-settings';
import { telegramBotUrl, telegramChannelUrl } from '@/lib/telegram-links';

const COLUMNS: FooterColumn[] = [
  {
    title: 'Покупцям',
    links: [
      { href: '/prigon', label: LANDING_INDEX_LABEL, testId: 'footer-link-prigon' },
      { href: '/calculator', label: CALCULATOR_LABEL },
      { href: '/ua', label: CATALOG_LABEL },
      { href: '/services', label: SERVICES_LABEL },
      { href: '/how-it-works', label: HOW_IT_WORKS_LABEL },
      { href: '/customs', label: CUSTOMS_LABEL },
      { href: '/prices', label: PRICES_LABEL },
      { href: '/cases', label: CASES_LABEL },
      { href: '/blog', label: BLOG_LABEL },
      { href: '/how-it-works#faq-block-title', label: FAQ_LABEL },
    ],
  },
  { title: 'Продавцям', links: [{ href: '/sell', label: SELL_LABEL }] },
  { title: 'Дилерам', links: [{ href: '/dealers/apply', label: DEALER_APPLY_LABEL }] },
  {
    title: 'Компанія',
    links: [{ href: '/about', label: ABOUT_LABEL, testId: 'footer-link-about' }, { href: '/contacts', label: CONTACTS_LABEL }],
  },
];

/** Links and requisites come from the site settings; when the API is down the footer shows only what is always there. */
export default async function Footer() {
  const [s, sections] = await Promise.all([getSiteConfig(60), getSiteSections()]);
  const owner = ownerTitle(s);
  const botUrl = telegramBotUrl(s);
  const channelUrl = telegramChannelUrl(s);
  return (
    <FooterView
      // The footer also stands on /ua, so the tagline names both directions.
      tagline={`Авто з аукціонів США під ключ${sections.flags.c2c ? ` · ${CATALOG_LABEL}` : ''}`}
      columns={COLUMNS.map(c => ({ ...c, links: visibleLinks(c.links, sections) }))}
      telegram={[
        ...(channelUrl ? [{ href: channelUrl, label: 'Канал', testId: 'footer-telegram-channel' }] : []),
        ...(botUrl ? [{ href: botUrl, label: 'Бот', testId: 'footer-telegram-bot' }] : []),
      ]}
      viberUrl={s?.viber_url}
      requisites={[
        owner && `${owner}${s?.owner_code ? `, код ${s.owner_code}` : ''}`, s?.support_email, s?.phone, s?.owner_address,
      ].filter((x): x is string => !!x)}
      partnerText={partnerPhrase(s?.partner_name)}
    />
  );
}
