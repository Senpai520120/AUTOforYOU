import Link from 'next/link';
import MetricClickZone from '@/components/home/MetricClickZone';
import CookieSettingsLink from '@/components/ui/CookieSettingsLink';
import type { FooterColumn } from '@/lib/sections';

export interface FooterTelegramLink {
  id: 'bot' | 'channel';
  label: string;
  href: string;
}

export interface FooterViewProps {
  /** Внутрішні посилання по колонках (lib/sections.ts, footerColumns); порожні колонки сюди не потрапляють. */
  columns: FooterColumn[];
  /** Реквізити для колонки «Компанія»: порожні рядки не передаються і не рендеряться. */
  requisites: string[];
  telegram: FooterTelegramLink[];
  /** Опис під назвою сайту. */
  tagline: string;
  /** Фраза про партнера (дисклеймер). */
  partnerText: string;
}

const LINK = 'inline-flex items-center min-h-11 hover:text-footer-foreground transition-colors';
const LEGAL: { href: string; label: string }[] = [
  { href: '/terms', label: 'Умови використання' },
  { href: '/rules', label: 'Правила розміщення' },
  { href: '/refund', label: 'Повернення коштів' },
  { href: '/privacy', label: 'Конфіденційність' },
  { href: '/cookies', label: 'Cookie' },
];

/** Презентаційна частина підвалу (без запитів): колонки, Telegram, юридичний рядок. */
export default function FooterView({ columns, requisites, telegram, tagline, partnerText }: FooterViewProps) {
  const company = columns.find(c => c.id === 'company');
  const rendered: { id: string; title: string; node: React.ReactNode }[] = [];
  for (const col of columns) {
    if (col.id === 'company') continue;
    rendered.push({ id: col.id, title: col.title, node: <ColumnLinks column={col} /> });
  }
  if (company || requisites.length > 0) {
    rendered.push({
      id: 'company',
      title: 'Компанія',
      node: (
        <>
          {company && <ColumnLinks column={company} />}
          {requisites.length > 0 && (
            <ul className="mt-1 space-y-1 text-xs" data-testid="footer-requisites">
              {requisites.map(r => <li key={r} className="break-words">{r}</li>)}
            </ul>
          )}
        </>
      ),
    });
  }
  if (telegram.length > 0) {
    rendered.push({
      id: 'telegram',
      title: 'Telegram',
      node: (
        <MetricClickZone metric="telegram_click">
          <ul data-testid="footer-telegram">
            {telegram.map(t => (
              <li key={t.id}>
                <a href={t.href} target="_blank" rel="noopener noreferrer" className={LINK} data-testid={`footer-telegram-${t.id}`}>{t.label}</a>
              </li>
            ))}
          </ul>
        </MetricClickZone>
      ),
    });
  }

  return (
    <footer data-on-dark className="bg-footer text-footer-muted mt-auto py-8">
      <div className="max-w-7xl mx-auto px-4 text-sm">
        {/* Футер показується і на /ua — сторінці локальних оголошень, тому опис
            покриває обидва напрямки, а не тільки імпорт. */}
        <p className="font-semibold text-footer-foreground mb-1">AUTOforYOU</p>
        <p>{tagline}</p>
        {rendered.length > 0 && (
          <div data-testid="footer-columns" className="mt-6 grid grid-cols-1 gap-x-8 gap-y-6 sm:grid-cols-[repeat(auto-fit,minmax(11rem,1fr))]">
            {rendered.map(c => (
              <section key={c.id} aria-labelledby={`footer-col-${c.id}`} data-testid={`footer-col-${c.id}`}>
                <h2 id={`footer-col-${c.id}`} className="mb-1 text-sm font-semibold text-footer-foreground">{c.title}</h2>
                {c.node}
              </section>
            ))}
          </div>
        )}
        <nav aria-label="Юридичні документи" className="mt-6 flex items-center gap-x-5 text-xs text-footer-muted flex-wrap border-t border-footer-muted/30 pt-2">
          {LEGAL.map(l => <Link key={l.href} href={l.href} className={LINK}>{l.label}</Link>)}
          <CookieSettingsLink />
        </nav>
        <p className="mt-3 text-xs text-footer-muted">{partnerText}</p>
      </div>
    </footer>
  );
}

function ColumnLinks({ column }: { column: FooterColumn }) {
  return (
    <nav aria-label={column.title}>
      <ul>
        {column.links.map(l => (
          <li key={l.id}>
            <Link href={l.href} className={LINK} data-testid={`footer-link-${l.id}`}>{l.label}</Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
