import type { Metadata } from 'next';
import Link from 'next/link';
import { Camera, ShieldCheck, Users, type LucideIcon } from 'lucide-react';
import { getC2CFlags } from '@/lib/c2c';
import { getSiteSettings } from '@/lib/site-settings';
import { CATALOG_LABEL, HOME_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { breadcrumbLd } from '@/lib/jsonld';
import JsonLd from '@/components/seo/JsonLd';
import MetricClickZone from '@/components/home/MetricClickZone';
import { Card, CardContent } from '@/components/shadcn/card';
import { ICON_STROKE } from '@/lib/utils';

// Прапорці й строк модерації — з API: без force-dynamic Next запік би значення на момент build.
export const dynamic = 'force-dynamic';

const SELL_LABEL = 'Продати авто';

export const metadata: Metadata = buildMetadata({
  title: SELL_LABEL,
  description: 'Як продати авто в Україні: подайте оголошення, дочекайтесь модерації та отримуйте дзвінки від покупців.',
  path: '/sell',
});

const BENEFITS: { title: string; text: string; icon: LucideIcon }[] = [
  { title: 'Покупці напряму', text: 'Контакт покупця — без посередників.', icon: Users },
  { title: 'Перевірка перед публікацією', text: 'Кожне оголошення проходить модерацію.', icon: ShieldCheck },
  { title: 'Фото й опис', text: 'Додайте фото, ціну, пробіг і стан авто.', icon: Camera },
];

const STEPS = [
  { title: 'Заповніть оголошення', text: 'Марка, модель, рік, ціна, фото та ваш телефон.' },
  { title: 'Модерація', text: 'Ми перевіряємо оголошення на відповідність правилам.' },
  { title: 'Публікація', text: 'Оголошення з’являється в каталозі, покупці телефонують вам.' },
];

const CTA_CLS =
  'inline-flex min-h-11 items-center justify-center rounded-lg bg-primary px-6 font-semibold text-primary-foreground hover:bg-primary/90';

export default async function SellPage() {
  const [c2c, settings] = await Promise.all([getC2CFlags(), getSiteSettings()]);
  const hours = settings?.listing_moderation_hours;
  const moderationTerm = hours && hours > 0 ? `Орієнтовний строк модерації — до ${hours} год.` : '';
  const botUsername = settings?.telegram_bot_username?.trim().replace(/^@/, '') ?? '';
  const canPost = c2c.enabled && c2c.postingEnabled;

  return (
    <div className="mx-auto max-w-3xl px-4 py-10 space-y-10">
      <JsonLd data={breadcrumbLd([{ name: HOME_LABEL, path: '/' }, { name: SELL_LABEL, path: '/sell' }])} />
      <header>
        <h1 className="mb-3 text-2xl font-bold text-foreground">{SELL_LABEL}</h1>
        <p className="text-muted-foreground">
          Розмістіть оголошення в розділі «{CATALOG_LABEL}» і отримуйте звернення від покупців.
        </p>
      </header>

      <section aria-labelledby="sell-benefits">
        <h2 id="sell-benefits" className="mb-4 text-xl font-bold text-foreground">Чому тут</h2>
        <ul className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          {BENEFITS.map(b => (
            <li key={b.title}>
              <Card className="h-full">
                <CardContent className="space-y-2">
                  <b.icon className="size-6 text-link" strokeWidth={ICON_STROKE} aria-hidden="true" />
                  <h3 className="font-semibold text-card-foreground">{b.title}</h3>
                  <p className="text-sm text-muted-foreground">{b.text}</p>
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="sell-steps">
        <h2 id="sell-steps" className="mb-4 text-xl font-bold text-foreground">Як це працює</h2>
        <ol className="space-y-3">
          {STEPS.map((s, i) => (
            <li key={s.title} className="rounded-xl border border-border bg-card p-4">
              <h3 className="font-semibold text-card-foreground">
                <span className="mr-2 text-link">{i + 1}.</span>
                {s.title}
              </h3>
              <p className="mt-1 text-sm text-muted-foreground">{s.text}</p>
            </li>
          ))}
        </ol>
        {moderationTerm && (
          <p className="mt-3 text-sm text-muted-foreground" data-testid="sell-moderation-term">{moderationTerm}</p>
        )}
      </section>

      {/* Блок дії: подача відкрита — форма; закрита — бот; бота немає — блоку немає (посилання на /local/new тоді не показуємо). */}
      {canPost ? (
        <div data-testid="sell-cta">
          <Link href="/local/new" className={CTA_CLS}>Подати оголошення</Link>
        </div>
      ) : botUsername ? (
        <div data-testid="sell-cta" className="space-y-2">
          <p className="text-sm text-muted-foreground">Подача оголошень скоро відкриється. Повідомимо про запуск у Telegram.</p>
          <MetricClickZone metric="telegram_click">
            <a href={`https://t.me/${botUsername}`} target="_blank" rel="noopener noreferrer" className={CTA_CLS}>
              Написати в Telegram
            </a>
          </MetricClickZone>
        </div>
      ) : null}
    </div>
  );
}
