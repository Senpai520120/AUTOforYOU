import Link from 'next/link';
import MetricClickZone from '@/components/home/MetricClickZone';
import CookieSettingsLink from '@/components/ui/CookieSettingsLink';
import { getSiteConfig } from '@/lib/site-config';
import { ownerTitle, partnerPhrase } from '@/lib/site-settings';
import { telegramBotUrl, telegramChannelUrl } from '@/lib/telegram-links';
import { getSiteSections } from '@/lib/sections.server';
import { visibleLinks } from '@/lib/sections';
import { ABOUT_LABEL, CATALOG_LABEL, FAQ_LABEL, HOW_IT_WORKS_LABEL, LANDING_INDEX_LABEL } from '@/lib/labels';

const INFO_LINKS = [
  { href: '/how-it-works', label: HOW_IT_WORKS_LABEL },
  { href: '/prigon', label: LANDING_INDEX_LABEL, testId: 'footer-link-prigon' },
  { href: '/about', label: ABOUT_LABEL, testId: 'footer-link-about' },
  { href: '/how-it-works#faq-block-title', label: FAQ_LABEL },
];

/** Серверний підвал: реквізити з налаштувань сайту; при недоступному API — без них. */
export default async function Footer() {
  const [s, sections] = await Promise.all([getSiteConfig(60), getSiteSections()]);
  const infoLinks = visibleLinks(INFO_LINKS, sections);
  const owner = ownerTitle(s);
  const tgUrl = telegramChannelUrl(s);
  const botUrl = telegramBotUrl(s);
  const contacts = [s?.support_email, s?.phone, s?.owner_address].filter(Boolean) as string[];
  // Роздільники ставляться лише між наявними пунктами: прихований пункт не лишає «·» навислим.
  const requisites: { key: string; text: string; href?: string }[] = [
    ...(owner ? [{ key: 'owner', text: `${owner}${s?.owner_code ? `, код ${s.owner_code}` : ''}` }] : []),
    ...contacts.map((c) => ({ key: `c-${c}`, text: c })),
    ...(tgUrl ? [{ key: 'tg', text: 'Telegram', href: tgUrl }] : []),
    ...(botUrl ? [{ key: 'bot', text: 'Telegram-бот', href: botUrl }] : []),
  ];

  return (
    <footer data-on-dark className="bg-footer text-footer-muted mt-auto py-8">
      <div className="max-w-7xl mx-auto px-4 text-center text-sm">
        {/* Футер показується і на /ua — сторінці локальних оголошень, тому опис
            покриває обидва напрямки, а не тільки імпорт. */}
        <p className="font-medium text-footer-foreground mb-1">AUTOforYOU</p>
        <p>Авто з аукціонів США під ключ{sections.flags.c2c ? ` · ${CATALOG_LABEL}` : ''}</p>
        {requisites.length > 0 && (
          <ul className="mt-2 flex flex-wrap justify-center items-center text-xs text-footer-muted" data-testid="footer-requisites">
            {requisites.map((r, i) => (
              <li key={r.key} className="inline-flex items-center">
                {i > 0 && <span aria-hidden="true" className="mx-2">·</span>}
                {r.href ? (
                  <MetricClickZone metric="telegram_click">
                  <a
                    href={r.href}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center min-h-11 hover:text-footer-foreground transition-colors"
                  >
                    {r.text}
                  </a>
                  </MetricClickZone>
                ) : r.text}
              </li>
            ))}
          </ul>
        )}
        {infoLinks.length > 0 && (
          <nav aria-label="Інформація про пригон" className="mt-4 flex justify-center items-center gap-x-5 text-xs text-footer-muted flex-wrap">
            {infoLinks.map(l => (
              <Link key={l.href} href={l.href} data-testid={l.testId} className="inline-flex items-center min-h-11 hover:text-footer-foreground transition-colors">{l.label}</Link>
            ))}
          </nav>
        )}
        <nav aria-label="Юридичні документи" className="mt-4 flex justify-center items-center gap-x-5 text-xs text-footer-muted flex-wrap">
          <Link href="/terms" className="inline-flex items-center min-h-11 hover:text-footer-foreground transition-colors">Умови використання</Link>
          <Link href="/rules" className="inline-flex items-center min-h-11 hover:text-footer-foreground transition-colors">Правила розміщення</Link>
          <Link href="/refund" className="inline-flex items-center min-h-11 hover:text-footer-foreground transition-colors">Повернення коштів</Link>
          <Link href="/privacy" className="inline-flex items-center min-h-11 hover:text-footer-foreground transition-colors">Конфіденційність</Link>
          <Link href="/cookies" className="inline-flex items-center min-h-11 hover:text-footer-foreground transition-colors">Cookie</Link>
          <CookieSettingsLink />
        </nav>
        <p className="mt-3 text-xs text-footer-muted">
          {partnerPhrase(s?.partner_name)}
        </p>
      </div>
    </footer>
  );
}
