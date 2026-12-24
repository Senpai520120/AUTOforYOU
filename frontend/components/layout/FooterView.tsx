import Link from 'next/link';
import MetricClickZone from '@/components/home/MetricClickZone';
import ViberLink from '@/components/home/ViberLink';
import CookieSettingsLink from '@/components/ui/CookieSettingsLink';

export interface FooterLink {
  href: string;
  label: string;
  testId?: string;
}

export interface FooterColumn {
  title: string;
  links: FooterLink[];
}

interface Props {
  tagline: string;
  columns: FooterColumn[];
  telegram: FooterLink[];
  viberUrl?: string;
  requisites: string[];
  partnerText: string;
}

const LEGAL_LINKS: FooterLink[] = [
  { href: '/terms', label: 'Умови використання' },
  { href: '/rules', label: 'Правила розміщення' },
  { href: '/refund', label: 'Повернення коштів' },
  { href: '/privacy', label: 'Конфіденційність' },
  { href: '/cookies', label: 'Cookie' },
];

const LINK = 'inline-flex items-center min-h-11 hover:text-footer-foreground transition-colors';
const TITLE = 'mb-1 font-medium text-footer-foreground';

/** Footer markup without data fetching, so that Storybook can show it filled and empty. */
export default function FooterView({ tagline, columns, telegram, viberUrl, requisites, partnerText }: Props) {
  return (
    <footer data-on-dark className="mt-auto bg-footer py-10 text-sm text-footer-muted">
      <div className="mx-auto max-w-7xl px-4">
        <div className="flex flex-col gap-8 md:flex-row md:justify-between md:gap-12">
          <div className="md:max-w-xs">
            <p className={TITLE}>AUTOforYOU</p>
            <p>{tagline}</p>
          </div>
          <div className="grid grid-cols-2 gap-x-8 gap-y-6 md:flex md:gap-12">
            {columns.filter(c => c.links.length > 0).map(c => (
              <nav key={c.title} aria-label={c.title} data-testid="footer-column">
                <p className={TITLE}>{c.title}</p>
                <ul>
                  {c.links.map(l => (
                    <li key={l.href}><Link href={l.href} prefetch={false} data-testid={l.testId} className={LINK}>{l.label}</Link></li>
                  ))}
                </ul>
              </nav>
            ))}
            {telegram.length > 0 && (
              <nav aria-label="Telegram" data-testid="footer-column">
                <p className={TITLE}>Telegram</p>
                <MetricClickZone metric="telegram_click">
                  <ul>
                    {telegram.map(l => (
                      <li key={l.href}>
                        <a href={l.href} target="_blank" rel="noopener noreferrer" data-testid={l.testId} className={LINK}>{l.label}</a>
                      </li>
                    ))}
                  </ul>
                </MetricClickZone>
              </nav>
            )}
            {viberUrl && (
              <nav aria-label="Viber" data-testid="footer-column">
                <p className={TITLE}>Viber</p>
                <ViberLink url={viberUrl} className={LINK}>Написати</ViberLink>
              </nav>
            )}
          </div>
        </div>
        <div className="mt-8 border-t border-footer-muted/30 pt-4 text-xs">
          {requisites.length > 0 && (
            <ul className="flex flex-wrap items-center gap-y-1" data-testid="footer-requisites">
              {requisites.map((text, i) => (
                <li key={text} className="inline-flex items-center">
                  {/* Separators stand only between items that exist. */}
                  {i > 0 && <span aria-hidden="true" className="mx-2">·</span>}
                  {text}
                </li>
              ))}
            </ul>
          )}
          <p className="mt-2">{partnerText}</p>
          <nav aria-label="Юридичні документи" className="mt-2 flex flex-wrap items-center gap-x-5">
            {LEGAL_LINKS.map(l => <Link key={l.href} href={l.href} prefetch={false} className={LINK}>{l.label}</Link>)}
            <CookieSettingsLink />
          </nav>
        </div>
      </div>
    </footer>
  );
}
