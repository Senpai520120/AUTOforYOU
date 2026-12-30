import type { Metadata } from 'next';
import { buildMetadata } from '@/lib/seo';
import { breadcrumbLd } from '@/lib/jsonld';
import { CALCULATOR_LABEL, HOME_LABEL } from '@/lib/labels';
import JsonLd from '@/components/seo/JsonLd';
import CalculatorPriceTable from '@/components/calculator/CalculatorPriceTable';

// The price table is API data: without this Next would prerender the page without it at build time.
export const dynamic = 'force-dynamic';

// Demo rates — do not index until real rates exist (noindex stays, OG tags are needed for the link preview).
export const metadata: Metadata = buildMetadata({
  title: 'Калькулятор вартості',
  description: 'Розрахуйте орієнтовну вартість авто з аукціонів США під ключ: аукціонний збір, доставка, розмитнення, акциз, мито, ПДВ, пенсійний збір.',
  path: '/calculator',
  noindex: true,
  ownImage: true,
});

export default function CalculatorLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <JsonLd data={breadcrumbLd([{ name: HOME_LABEL, path: '/' }, { name: CALCULATOR_LABEL, path: '/calculator' }])} />
      {children}
      {/* No Suspense: a streamed block stays hidden without JS, and crawlers and AI agents would miss the figures. */}
      <CalculatorPriceTable />
    </>
  );
}
