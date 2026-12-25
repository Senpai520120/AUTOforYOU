import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import JsonLd from '@/components/seo/JsonLd';
import { findPrices, getPrices } from '@/lib/content';
import { formatNumber, formatUah, formatUsd } from '@/lib/format';
import { HOME_LABEL, PRICES_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { breadcrumbLd } from '@/lib/jsonld';
import type { ServicePriceRow } from '@/lib/types';

// API data: without force-dynamic Next would prerender at build time, when the backend is unreachable.
export const dynamic = 'force-dynamic';

export async function generateMetadata(): Promise<Metadata> {
  return buildMetadata({
    title: PRICES_LABEL,
    description: 'Послуги з пригону авто з США: ціни та етапи оплати.',
    path: '/prices',
    noindex: (await getPrices()).length === 0,
  });
}

function priceText({ price, currency }: ServicePriceRow): string {
  if (currency === 'USD') return formatUsd(price);
  if (currency === 'UAH') return formatUah(price);
  return `€${formatNumber(price)}`;
}

export default async function PricesPage() {
  const rows = await findPrices();
  if (rows.length === 0) notFound();
  const crumbs = [{ name: HOME_LABEL, path: '/' }, { name: PRICES_LABEL, path: '/prices' }];
  return (
    <div className="max-w-3xl mx-auto">
      <JsonLd data={breadcrumbLd(crumbs)} />
      <Breadcrumbs crumbs={crumbs} />
      <h1 className="text-2xl font-medium text-foreground mt-4 mb-6">{PRICES_LABEL}</h1>
      <p className="mb-4 text-sm text-muted-foreground">
        Супровід доставки та допомогу з розмитненням надаємо разом із нашим брокером. Чи входять вони в суму, видно в рядку «Послуги брокера» калькулятора.
      </p>
      <ul className="divide-y divide-border" data-testid="price-list">
        {rows.map((r, i) => (
          <li key={i} className="py-4">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4">
              <h2 className="font-medium text-foreground">{r.service}</h2>
              <span className="text-lg tabular-nums text-foreground">{priceText(r)}</span>
            </div>
            <p className="mt-1 text-sm text-muted-foreground">Оплата: {r.payment_stage}</p>
            {r.refund_condition && (
              <p className="mt-1 text-sm text-muted-foreground whitespace-pre-line">Повернення: {r.refund_condition}</p>
            )}
          </li>
        ))}
      </ul>
      <p className="mt-8 text-xs text-muted-foreground">Послугу пригону надає партнер, а не AUTOforYOU.</p>
    </div>
  );
}
