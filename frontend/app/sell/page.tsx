import type { Metadata } from 'next';
import Link from 'next/link';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import JsonLd from '@/components/seo/JsonLd';
import MetricClickZone from '@/components/home/MetricClickZone';
import RouteSteps from '@/components/content/RouteSteps';
import { Button } from '@/components/shadcn/button';
import { getC2CFlags } from '@/lib/c2c';
import { breadcrumbLd } from '@/lib/jsonld';
import { CATALOG_LABEL, HOME_LABEL, SELL_LABEL, moderationTermText } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { failIfSettingsUnknown, getSiteSettings } from '@/lib/site-settings';
import { telegramBotUrl, telegramChannelUrl } from '@/lib/telegram-links';

// Flags and the moderation term come from the API: prerendering at build time would freeze the fallbacks.
export const dynamic = 'force-dynamic';

export async function generateMetadata(): Promise<Metadata> {
  const c2c = await getC2CFlags();
  return buildMetadata({
    title: SELL_LABEL,
    description: 'Як продати авто в Україні: подайте оголошення, пройдіть модерацію та домовляйтеся з покупцями напряму.',
    path: '/sell',
    noindex: !c2c.enabled,
  });
}

const BENEFITS = [
  { title: 'Покупці напряму', text: 'Покупець пише або телефонує вам, без посередників.' },
  { title: 'Телефон не у відкритому доступі', text: 'Номер відкривається лише після натискання «Показати телефон».' },
  { title: 'Перевірка перед публікацією', text: 'Кожне оголошення проходить модерацію, тож поруч із вашим не буде спаму.' },
];

export default async function SellPage() {
  await failIfSettingsUnknown();
  const [c2c, settings] = await Promise.all([getC2CFlags(), getSiteSettings()]);
  const canPost = c2c.enabled && c2c.postingEnabled;
  const telegramUrl = telegramChannelUrl(settings) || telegramBotUrl(settings);
  const steps = [
    { title: 'Заповніть оголошення', text: 'Марка, модель, рік, пробіг, ціна, місто та фото. Телефон підтверджують один раз через Telegram, тож він має бути під рукою.' },
    { title: 'Модерація', text: ['Перевіряємо оголошення на відповідність правилам.', moderationTermText(settings?.listing_moderation_hours)].filter(Boolean).join(' ') },
    { title: 'Публікація', text: `Оголошення з’являється в розділі «${CATALOG_LABEL}», а ви отримуєте звернення.` },
  ];
  const crumbs = [{ name: HOME_LABEL, path: '/' }, { name: SELL_LABEL, path: '/sell' }];

  return (
    <div className="mx-auto max-w-3xl space-y-12">
      <JsonLd data={breadcrumbLd(crumbs)} />
      <header>
        <Breadcrumbs crumbs={crumbs} />
        <h1 className="mt-4 text-3xl font-medium text-foreground">{SELL_LABEL}</h1>
        <p className="mt-3 text-lg text-muted-foreground">
          Розмістіть оголошення в розділі «{CATALOG_LABEL}» і домовляйтеся з покупцями самі.
        </p>
        {/* Posting closed and no Telegram: there is no next step to offer, so no button. */}
        {canPost ? (
          <Button asChild size="lg" className="mt-6">
            <Link href="/local/new" data-testid="sell-cta">Подати оголошення</Link>
          </Button>
        ) : telegramUrl ? (
          <MetricClickZone metric="telegram_click">
            <p className="mt-6 text-foreground">Подача оголошень скоро відкриється. Новини — у нашому Telegram.</p>
            <Button asChild size="lg" className="mt-3">
              <a href={telegramUrl} target="_blank" rel="noopener noreferrer" data-testid="sell-cta">Відкрити Telegram</a>
            </Button>
          </MetricClickZone>
        ) : (
          <p className="mt-6 text-foreground">Подача оголошень скоро відкриється.</p>
        )}
      </header>

      <section aria-labelledby="sell-steps">
        <h2 id="sell-steps" className="mb-6 text-2xl font-medium text-foreground">Як подати оголошення</h2>
        <RouteSteps steps={steps} listTestId="sell-steps" />
      </section>

      <section aria-labelledby="sell-benefits">
        <h2 id="sell-benefits" className="mb-6 text-2xl font-medium text-foreground">Що ви отримуєте</h2>
        <dl className="space-y-4">
          {BENEFITS.map(b => (
            <div key={b.title}>
              <dt className="font-medium text-foreground">{b.title}</dt>
              <dd className="mt-1 text-sm text-muted-foreground">{b.text}</dd>
            </div>
          ))}
        </dl>
      </section>
    </div>
  );
}
