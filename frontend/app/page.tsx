import type { Metadata } from 'next';
import Link from 'next/link';
import { ArrowRight, Check, Handshake, MapPin, PenLine, Ship, TriangleAlert, Wrench, type LucideIcon } from 'lucide-react';
import { CATALOG_LABEL, HERO_LABELS } from '@/lib/labels';
import { getShownC2CFlags } from '@/lib/c2c';
import { getDemoNote } from '@/lib/site-config';
import { getShownSettings, supportContact } from '@/lib/site-settings';
import { telegramBotUrl, telegramChannelUrl } from '@/lib/telegram-links';
import { faqLd, organizationLd, websiteLd } from '@/lib/jsonld';
import JsonLd from '@/components/seo/JsonLd';
import { buildMetadata } from '@/lib/seo';
import { serverGet } from '@/lib/server-api';
import { getHomeExample, getLandingList, POPULAR_LANDINGS_LIMIT } from '@/lib/landings';
import { getSiteSections } from '@/lib/sections.server';
import { isSectionVisible } from '@/lib/sections';
import PopularModels from '@/components/landing/PopularModels';
import LeadForm from '@/components/leads/LeadForm';
import LeadTerms from '@/components/home/LeadTerms';
import FaqBlock from '@/components/content/FaqBlock';
import { Button } from '@/components/shadcn/button';
import { getCases, getHowItWorks } from '@/lib/content';
import CasesTeaser from '@/components/home/CasesTeaser';
import HomeHero from '@/components/home/HomeHero';
import NumbersStrip from '@/components/home/NumbersStrip';
import CalcExample from '@/components/home/CalcExample';
import FreshListings from '@/components/home/FreshListings';
import { getHomeListings } from '@/lib/home-listings';
import HomeVisitTracker from '@/components/home/HomeVisitTracker';
import MetricClickZone from '@/components/home/MetricClickZone';
import TelegramBlock from '@/components/home/TelegramBlock';
import CabinetTeaser from '@/components/home/CabinetTeaser';
import { ICON_STROKE } from '@/lib/utils';
import { formatDate, formatNumber, formatUah, formatUsd } from '@/lib/format';
import RouteSteps from '@/components/content/RouteSteps';
import type { FuelOption, LandingListItem } from '@/lib/types';

/**
 * Rendered on each request, not at build time.
 *
 * Without this Next prerendered the home page during `npm run build` inside
 * the build container, where backend:8000 is unavailable. Both requests failed into the
 * catch, and empty fallbacks were baked into the HTML: no fresh lots, no rate.
 * The data itself is cached at the fetch level, so there is no extra load.
 */
export const dynamic = 'force-dynamic';

export async function generateMetadata(): Promise<Metadata> {
  // The local catalogue is promised only while its section is open.
  const catalog = (await getShownC2CFlags()).enabled ? ', каталог місцевих оголошень' : '';
  return buildMetadata({
    title: 'AUTOforYOU — пригон авто з США під ключ',
    absoluteTitle: true,
    description:
      `Пригон авто з аукціонів США Copart та IAAI під ключ: калькулятор вартості з розмитненням, доставка в Україну${catalog}.`,
    path: '/',
    ownImage: true,
  });
}

type HomeRates = { usd_uah?: { value: string; date: string } | null; options?: { fuel_types?: FuelOption[] } };

/** Shown only while the shipments module is on (13.4): otherwise the promise is false. */
const TRACKING_PHRASE = 'Контейнер відстежується в особистому кабінеті.';

const STEPS = [
  { title: 'Обираєте лот', text: 'Знаходите авто на Copart або IAAI. Перевіряєте VIN і стан.' },
  { title: 'Рахуєте вартість', text: 'Калькулятор показує орієнтовну суму: аукціонний збір, логістика, розмитнення.' },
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
/** The rest of the questions live on the process page. */
const HOME_FAQ_LIMIT = 5;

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
 * Masters have two actions (search and a request to the feed), so the card cannot be one link:
 * the title link is stretched over it and the request button sits above.
 */
function MastersCard({ withRequest }: { withRequest: boolean }) {
  return (
    <div data-testid="home-masters"
      className={`${DIRECTION_LINK} relative has-[a[data-card-link]:focus-visible]:outline-2 has-[a[data-card-link]:focus-visible]:outline-offset-2 has-[a[data-card-link]:focus-visible]:outline-ring`}>
      <DirectionTitle icon={Wrench}>
        <Link href="/services" data-card-link className="after:absolute after:inset-0 focus-visible:outline-none">
          Майстри та автопослуги
        </Link>
      </DirectionTitle>
      <p className="text-sm text-muted-foreground">
        Оберіть, що потрібно зробити з авто, порівняйте майстрів і залиште заявку.
      </p>
      {withRequest && (
        <Button asChild variant="outline" className="relative z-10 mt-auto min-h-11 self-start">
          <Link href="/services/request">Опублікувати заявку</Link>
        </Button>
      )}
    </div>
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
                <span className="block text-lg font-medium tabular-nums text-card-foreground">{formatUsd(m.total_usd_full ?? m.total_usd, 0)}</span>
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
  const [rates, c2c, demoNote, settings, landings, sections, howItWorks, cases] = await Promise.all([
    serverGet<HomeRates>('/api/v1/pricing/rates/', 3600), getShownC2CFlags(), getDemoNote(), getShownSettings(), getLandingList(), getSiteSections(), getHowItWorks(), getCases(),
  ]);
  const usdRate = rates?.usd_uah;
  const estimates = (landings ?? []).slice(0, HERO_ESTIMATES);
  const [example, listings] = await Promise.all([
    getHomeExample(landings), c2c.enabled ? getHomeListings() : null,
  ]);
  const numbers = [
    usdRate && { label: `Курс НБУ на ${formatDate(usdRate.date)}`, value: `${formatNumber(usdRate.value, 4)} грн/$` },
    listings?.exact && listings.count > 0 && { label: 'Оголошень у каталозі', value: String(listings.count) },
  ].filter(n => !!n);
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
  const localShown = c2c.enabled || !!newsUrl;
  const mastersShown = isSectionVisible('/services', sections);
  const directions = 1 + Number(localShown) + Number(mastersShown);
  // «Продати авто» is a second card of the local direction, not a direction of its own.
  const directionCards = directions + (c2c.enabled && c2c.postingEnabled ? 1 : 0);
  const directionColumns = ['', '', 'md:grid-cols-2', 'md:grid-cols-3', 'md:grid-cols-2 xl:grid-cols-4'][directionCards];
  const faq = howItWorks?.faq.slice(0, HOME_FAQ_LIMIT) ?? [];

  return (
    <div className="space-y-20">
      {/* The FAQ markup describes exactly the questions shown below; null without them. */}
      <JsonLd data={[organizationLd(settings), websiteLd(), faqLd(faq)].filter(d => d !== null)} />
      <HomeVisitTracker />
      {/* Hero: split, text left, the estimate sheet right (single column when there is nothing real to show). */}
      <section className={`grid items-center gap-10 pt-4 md:pt-10 ${estimates.length ? 'lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:gap-16' : ''}`}>
        <HomeHero c2c={c2c.enabled} fuelTypes={rates?.options?.fuel_types ?? []}>
          <a href="#home-lead" className="mt-4 inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80">
            {HERO_LABELS.manager}
          </a>
        </HomeHero>
        {estimates.length > 0 && <HeroEstimates models={estimates} demoNote={demoNote} />}
      </section>

      <NumbersStrip numbers={numbers} />

      {/* Directions — removes the confusion between import and the local catalog */}
      <section aria-labelledby="directions-heading">
        <h2 id="directions-heading" className={H2}>
          {/* With masters there are more cards than directions, so the heading does not count them. */}
          {localShown && !mastersShown ? 'Два напрямки' : 'З чого почати'}
        </h2>
        <div className={`grid grid-cols-1 gap-4 ${directionColumns}`}>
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
          {mastersShown && (
            <MetricClickZone metric="home_cta_directions">
              <MastersCard withRequest={isSectionVisible('/services/request', sections)} />
            </MetricClickZone>
          )}
        </div>
      </section>

      {/* How it works: route line (signature) */}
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

      {/* A separate section with its own heading, outside «Як це працює». null/empty list — no block */}
      <PopularModels models={landings} limit={POPULAR_LANDINGS_LIMIT} showAll metric="home_cta_models" />

      {/* What is included in the calculation */}
      <section aria-labelledby="cost-heading" data-on-dark
        className="grid gap-8 rounded-xl bg-header px-6 py-10 text-header-foreground lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-16 lg:px-10">
        <div>
          <h2 id="cost-heading" className="mb-3 text-2xl font-medium">
            Скільки коштує пригон і розмитнення авто з США
          </h2>
          <p className="max-w-prose text-sm text-header-foreground/70">
            Калькулятор розкладає суму на статті, а те, що в неї не входить (комісія брокера, сертифікація та
            інше), перелічує під результатом. Кожен розрахунок зберігає
            знімок застосованих ставок і курсу, тож до нього можна повернутися пізніше.
          </p>
        </div>
        <ul className="grid grid-cols-1 gap-x-8 sm:grid-cols-2">
          {COST_ITEMS.map(item => (
            <li key={item} className="flex items-start gap-3 border-b border-header-foreground/15 py-3 text-sm">
              <Check className="mt-0.5 size-4 shrink-0 text-header-foreground/70" strokeWidth={ICON_STROKE} aria-hidden="true" />
              <span>{item}</span>
            </li>
          ))}
        </ul>
      </section>

      <CasesTeaser cases={cases} />

      <section id="home-lead" aria-labelledby="home-lead-heading" data-testid="home-lead" className="scroll-mt-4">
        <h2 id="home-lead-heading" className={H2}>{HERO_LABELS.manager}</h2>
        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
          <LeadForm source="home" />
          <LeadTerms settings={settings} />
        </div>
      </section>

      <FreshListings listings={listings} minCount={settings?.home_listings_min} />

      {example && <CalcExample page={example} demoNote={demoNote} />}

      <TelegramBlock settings={settings} />
      <CabinetTeaser />

      <FaqBlock items={faq} testId="home-faq" />

      {/* For partners: one contact card (the dealer module is frozen). */}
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
