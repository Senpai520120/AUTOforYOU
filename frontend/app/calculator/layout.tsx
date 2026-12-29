import type { Metadata } from 'next';
import { preload } from 'react-dom';
import { CALC_OPTIONS_PATH } from '@/api/pricing';
import { API_URL } from '@/lib/config';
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
  // The form is built in the browser from these options: load them together with the HTML, not after hydration (F7).
  // The browser reuses the response only if the credentials mode is the same as in api/client.
  preload(`${API_URL}${CALC_OPTIONS_PATH}`, { as: 'fetch', crossOrigin: 'use-credentials' });
  return (
    <>
      <JsonLd data={breadcrumbLd([{ name: HOME_LABEL, path: '/' }, { name: CALCULATOR_LABEL, path: '/calculator' }])} />
      {children}
      {/* No Suspense: a streamed block stays hidden without JS, and crawlers and AI agents would miss the figures. */}
      <CalculatorPriceTable />
    </>
  );
}
