import type { Metadata } from 'next';
import Link from 'next/link';
import { ArrowRight, Check, Handshake, MapPin, PenLine, Ship, TriangleAlert, type LucideIcon } from 'lucide-react';
import { CATALOG_LABEL } from '@/lib/labels';
import { getC2CFlags } from '@/lib/c2c';
import { getDemoNote } from '@/lib/site-config';
import { getSiteSettings, supportContact } from '@/lib/site-settings';
import { telegramBotUrl, telegramChannelUrl } from '@/lib/telegram-links';
import { organizationLd, websiteLd } from '@/lib/jsonld';
import JsonLd from '@/components/seo/JsonLd';
import { buildMetadata } from '@/lib/seo';
import { serverGet } from '@/lib/server-api';
import { getLandingList, POPULAR_LANDINGS_LIMIT } from '@/lib/landings';
import { getSiteSections } from '@/lib/sections.server';
import { isSectionVisible } from '@/lib/sections';
import PopularModels from '@/components/landing/PopularModels';
import HomeVisitTracker from '@/components/home/HomeVisitTracker';
import MetricClickZone from '@/components/home/MetricClickZone';
import { Button } from '@/components/shadcn/button';
import { ICON_STROKE } from '@/lib/utils';
import { formatUah, formatUsd } from '@/lib/format';
import RouteSteps from '@/components/content/RouteSteps';
import type { LandingListItem } from '@/lib/types';

/**
 * Рендер на кожен запит, а не на етапі збірки.
 *
 * Без цього Next пререндерив головну під час `npm run build` всередині
 * білд-контейнера, де backend:8000 недоступний. Обидва запити падали в
 * catch, і в HTML запікалися порожні фолбэки: ні свіжих лотів, ні курсу.
 * Дані самі кешуються на рівні fetch, тож зайвого навантаження немає.
 */
export const dynamic = 'force-dynamic';

export const metadata: Metadata = buildMetadata({
  title: 'AUTOforYOU — пригон авто з США під ключ',
  absoluteTitle: true,
  description:
    'Пригон авто з аукціонів США Copart та IAAI під ключ: калькулятор вартості з розмитненням, доставка в Україну, каталог місцевих оголошень.',
  path: '/',
  ownImage: true,
});

type ExchangeRate = { from_currency: string; to_currency: string; rate: number; date: string };

/** Актуальний курс НБУ через спільний serverGet (кеш 1 год). null — блок покаже формулу без цифри. */
async function fetchUsdRate(): Promise<ExchangeRate | null> {
  const data = await serverGet<{ exchange_rates?: ExchangeRate[] }>('/api/v1/pricing/rates/', 3600);
  return data?.exchange_rates?.find(r => r.from_currency === 'USD' && r.to_currency === 'UAH') ?? null;
}

/** Shown only while the shipments module is on (13.4): otherwise the promise is false. */
const TRACKING_PHRASE = 'Контейнер відстежується в особистому кабінеті.';

const STEPS = [
  { title: 'Обираєте лот', text: 'Знаходите авто на Copart або IAAI. Перевіряєте VIN і стан.' },
  { title: 'Рахуєте вартість', text: 'Калькулятор показує повну суму «під ключ»: аукціонний збір, логістика, розмитнення.' },
  { title: 'Викуп і доставка', text: 'Авто їде на склад у США, далі морем до порту ЄС і автовозом в Україну.' },
  { title: 'Розмитнення', text: 'Акциз, мито, ПДВ і пенсійний збір.' },
];

const COST_ITEMS = [
  'Ставка на аукціоні',
  'Аукціонний збір і супутні збори аукціону',
  'Доставка до порту США',
  'Морський фрахт до порту ЄС',
  'Доставка ЄС → Україна',
  'Акциз — залежить від палива та об’єму двигуна',
  'Мито та ПДВ',
  'Пенсійний збір',
];

/** How many model estimates the hero shows: enough to compare, short enough to scan. */
const HERO_ESTIMATES = 4;

const H2 = 'mb-6 text-2xl font-medium text-foreground';
const DIRECTION_LINK =
  'group flex h-full flex-col gap-2 rounded-xl border border-border bg-card p-6 transition-colors hover:border-foreground/40 hover:bg-muted/40';

function DirectionTitle({ icon: Icon, children }: { icon: LucideIcon; children: React.ReactNode }) {
  return (
    <h3 className="flex items-center gap-2 text-lg font-medium text-card-foreground transition-colors group-hover:text-link">
      <Icon className="size-[18px] shrink-0 text-muted-foreground" strokeWidth={ICON_STROKE} aria-hidden="true" />
      {children}
      {/* The whole card is a link: an always-visible arrow says so without hovering (touch screens). */}
      <ArrowRight className="ml-auto size-[18px] shrink-0 text-muted-foreground transition-colors group-hover:text-link" strokeWidth={ICON_STROKE} aria-hidden="true" />
    </h3>
  );
}

/**
 * The hero "moment": real totals from published model pages (each one is a stored calculator run),
 * set like an estimate sheet. Amounts come as Decimal strings and are only formatted, never re-computed.
 */
function HeroEstimates({ models, demoNote }: { models: LandingListItem[]; demoNote: string | null }) {
  return (
    <div className="rounded-xl border border-border bg-card shadow-xs" data-testid="hero-estimates">
      <MetricClickZone metric="home_cta_models">
      <div className="border-b border-border px-5 py-4">
        <p className="font-medium text-card-foreground">Орієнтовно під ключ</p>
        <p className="mt-1 text-sm text-muted-foreground">Розрахунки калькулятора для сторінок моделей</p>
      </div>
      <ul className="divide-y divide-border">
        {models.map(m => (
          <li key={m.slug}>
            <Link
              href={`/prigon/${m.slug}`}
              className="flex min-h-14 items-center justify-between gap-4 px-5 py-3 transition-colors hover:bg-muted"
            >
              <span className="text-card-foreground">{m.make} {m.model}</span>
              <span className="text-right">
                <span className="block text-lg font-medium tabular-nums text-card-foreground">{formatUsd(m.total_usd, 0)}</span>
                <span className="block text-sm tabular-nums text-muted-foreground">{formatUah(m.total_uah, 0)}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
      </MetricClickZone>
      {demoNote && (
        <p className="flex items-start gap-2 border-t border-border px-5 py-3 text-sm text-foreground" data-testid="home-demo-note">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" strokeWidth={ICON_STROKE} aria-hidden="true" />
          {demoNote}
        </p>
      )}
    </div>
  );
}

export default async function Home() {
  const [usdRate, c2c, demoNote, settings, landings, sections] = await Promise.all([
    fetchUsdRate(), getC2CFlags(), getDemoNote(), getSiteSettings(), getLandingList(), getSiteSections(),
  ]);
  const estimates = (landings ?? []).slice(0, HERO_ESTIMATES);
  // The calculator already has the hero button and the header button: the import card leads to the models or the process instead.
  // /how-it-works answers 404 until its steps are published (13.3): fall back to the steps block on this page.
  const importHref = ['/prigon', '/how-it-works'].find(href => isSectionVisible(href, sections)) ?? '#how-heading';
  const steps = settings?.shipments_enabled === true
    ? STEPS.map((s, i) => (i === STEPS.length - 1 ? { ...s, text: `${s.text} ${TRACKING_PHRASE}` } : s))
    : STEPS;
  // Dealer applications are a frozen module (2.8, core/tests_module_flags.py): partners get the contact only.
  const partnerEmail = supportContact(settings);
  const showPartners = !!partnerEmail;
  // Catalog off: the card leads to our Telegram; without one there is no next step, so no card (13.8).
  const newsUrl = telegramChannelUrl(settings) || telegramBotUrl(settings);
  const directions = 1 + (c2c.enabled || newsUrl ? 1 : 0) + (c2c.enabled && c2c.postingEnabled ? 1 : 0);

  return (
    <div className="space-y-20">
      <JsonLd data={[organizationLd(settings), websiteLd()]} />
      <HomeVisitTracker />
      {/* Hero: split, text left, the estimate sheet right (single column when there is nothing real to show). */}
      <section className={`grid items-center gap-10 pt-4 md:pt-10 ${estimates.length ? 'lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:gap-16' : ''}`}>
        <div>
          <h1 className="max-w-[16ch] text-4xl font-medium leading-[1.05] tracking-[-0.02em] text-foreground md:text-6xl md:tracking-[-0.03em]">
            Пригон авто з США під ключ в Україну
          </h1>
          <p className="mt-6 max-w-[36rem] text-lg text-muted-foreground">
            Повна вартість авто з аукціонів Copart та IAAI ще до ставки: викуп, доставка морем і розмитнення в одному розрахунку.
          </p>
          {/* One action in the hero; the catalog is in the header and in «Два напрямки» right below. */}
          <div className="mt-8">
            <MetricClickZone metric="home_cta_hero">
            <Button asChild size="lg" className="bg-accent px-6 text-base text-accent-foreground hover:bg-accent/85">
              <Link href="/calculator">Порахувати вартість</Link>
            </Button>
            </MetricClickZone>
          </div>
          <div className="mt-6 space-y-2 text-sm text-muted-foreground">
            {usdRate && (
              <p>
                Курс НБУ на {usdRate.date}: <span className="tabular-nums text-foreground">{usdRate.rate} грн/$</span>
              </p>
            )}
          </div>
        </div>
        {estimates.length > 0 && <HeroEstimates models={estimates} demoNote={demoNote} />}
      </section>

      {/* Два напрямки — прибирає плутанину між імпортом і локальним каталогом */}
      <section aria-labelledby="directions-heading">
        <h2 id="directions-heading" className={H2}>
          {directions > 1 ? 'Два напрямки' : 'З чого почати'}
        </h2>
        <div className={`grid grid-cols-1 gap-4 ${directions === 3 ? 'md:grid-cols-3' : directions === 2 ? 'md:grid-cols-2' : ''}`}>
          <MetricClickZone metric="home_cta_directions">
          <Link href={importHref} className={DIRECTION_LINK}>
            <DirectionTitle icon={Ship}>Імпорт з аукціонів США</DirectionTitle>
            <p className="text-sm text-muted-foreground">
              Авто з Copart та IAAI: розрахунок «під ключ», викуп, доставка й розмитнення.
            </p>
          </Link>
          {c2c.enabled ? (
            <Link href="/ua" className={DIRECTION_LINK}>
              <DirectionTitle icon={MapPin}>{CATALOG_LABEL}</DirectionTitle>
              <p className="text-sm text-muted-foreground">
                Оголошення від власників і дилерів по всій Україні.
                {c2c.postingEnabled ? ' Подати своє — безкоштовно.' : ''}
              </p>
            </Link>
          ) : null}
          {c2c.enabled && c2c.postingEnabled && (
            <Link href="/sell" className={DIRECTION_LINK}>
              <DirectionTitle icon={PenLine}>Продати авто</DirectionTitle>
              <p className="text-sm text-muted-foreground">
                Оголошення в каталозі України: фото, ціна, місто. Публікація після модерації.
              </p>
            </Link>
          )}
          </MetricClickZone>
          {!c2c.enabled && newsUrl && (
            <MetricClickZone metric="telegram_click">
              <a href={newsUrl} target="_blank" rel="noopener noreferrer" data-testid="home-ua-soon" className={DIRECTION_LINK}>
                <DirectionTitle icon={MapPin}>{CATALOG_LABEL} — незабаром</DirectionTitle>
                <p className="text-sm text-muted-foreground">
                  Каталог авто від власників і дилерів готується до запуску. Новини — у нашому Telegram.
                </p>
              </a>
            </MetricClickZone>
          )}
        </div>
      </section>

      {/* Як це працює: маршрутна лінія (signature) */}
      <section aria-labelledby="how-heading">
        <h2 id="how-heading" className={H2}>
          Пригон авто з аукціонів США: як це працює
        </h2>
        <RouteSteps steps={steps} layout="responsive" />
        {/* The page answers 404 until its steps are published. */}
        {isSectionVisible('/how-it-works', sections) && (
          <Link href="/how-it-works" data-testid="home-steps-link" className="mt-4 inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80">
            Детальніше про кожен крок
          </Link>
        )}
      </section>

      {/* Окрема секція зі своїм заголовком, поза «Як це працює». null/порожній список — блоку немає */}
      <PopularModels models={landings} limit={POPULAR_LANDINGS_LIMIT} showAll metric="home_cta_models" />

      {/* Що входить у розрахунок */}
      <section aria-labelledby="cost-heading" className="grid gap-8 border-t border-border pt-12 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-16">
        <div>
          <h2 id="cost-heading" className="mb-3 text-2xl font-medium text-foreground">
            Скільки коштує пригон і розмитнення авто з США
          </h2>
          <p className="max-w-prose text-sm text-muted-foreground">
            Калькулятор розкладає суму на статті — без прихованих рядків. Кожен розрахунок зберігає
            знімок застосованих ставок і курсу, тож до нього можна повернутися пізніше.
          </p>
        </div>
        <ul className="grid grid-cols-1 gap-x-8 sm:grid-cols-2">
          {COST_ITEMS.map(item => (
            <li key={item} className="flex items-start gap-3 border-b border-border py-3 text-sm text-foreground">
              <Check className="mt-0.5 size-4 shrink-0 text-link" strokeWidth={ICON_STROKE} aria-hidden="true" />
              <span>{item}</span>
            </li>
          ))}
        </ul>
      </section>

      {/* Для партнерів: one contact card (the dealer module is frozen). */}
      {showPartners && (
        <section aria-labelledby="partners-heading" data-testid="home-partners">
          <h2 id="partners-heading" className={H2}>
            Для партнерів
          </h2>
          <div className="max-w-xl">
            {partnerEmail && (
              <a href={`mailto:${partnerEmail}`} className={DIRECTION_LINK}>
                <DirectionTitle icon={Handshake}>Співпраця</DirectionTitle>
                <p className="text-sm text-muted-foreground">
                  Дилерам, брокерам, перевізникам і автосервісам: напишіть на <span className="text-foreground">{partnerEmail}</span>.
                </p>
              </a>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
