import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import Link from 'next/link';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import ErrorState from '@/components/ui/ErrorState';
import JsonLd from '@/components/seo/JsonLd';
import ModelCards from '@/components/landing/ModelCards';
import { getSelection } from '@/lib/landings';
import { CALC_COST_LABEL, HOME_LABEL, LANDING_INDEX_LABEL } from '@/lib/labels';
import { DEMO_NOTE_FALLBACK, getDemoNote } from '@/lib/site-config';
import { buildMetadata } from '@/lib/seo';
import { breadcrumbLd } from '@/lib/jsonld';

// API data: without force-dynamic Next would prerender at build time, when the backend is unreachable.
export const dynamic = 'force-dynamic';

type Params = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Params): Promise<Metadata> {
  const { slug } = await params;
  const result = await getSelection(slug);
  const path = `/prigon/selection/${slug}`;
  if (result.status !== 'ok') {
    return buildMetadata({ title: LANDING_INDEX_LABEL, description: LANDING_INDEX_LABEL, path, noindex: true });
  }
  return buildMetadata({ title: result.data.title, description: result.data.intro.slice(0, 160), path });
}

export default async function SelectionPage({ params }: Params) {
  const { slug } = await params;
  const result = await getSelection(slug);
  if (result.status === 'notfound') notFound();
  if (result.status === 'error') {
    return (
      <div className="max-w-3xl mx-auto px-4 py-10">
        <h1 className="text-2xl font-medium text-foreground mb-6">{LANDING_INDEX_LABEL}</h1>
        <ErrorState error={null} />
      </div>
    );
  }

  const selection = result.data;
  const demoNote = await getDemoNote();
  const crumbs = [
    { name: HOME_LABEL, path: '/' }, { name: LANDING_INDEX_LABEL, path: '/prigon' },
    { name: selection.title, path: `/prigon/selection/${selection.slug}` },
  ];
  return (
    <div className="max-w-3xl mx-auto px-4 py-10">
      <JsonLd data={breadcrumbLd(crumbs)} />
      <Breadcrumbs crumbs={crumbs} />
      <h1 className="text-balance text-2xl font-medium text-foreground mt-4 mb-6">{selection.title}</h1>
      <p className="mb-6 text-muted-foreground whitespace-pre-line">{selection.intro}</p>
      {selection.results.some((l) => l.is_demo) && (
        <p className="mb-4 text-sm text-foreground bg-warning/15 border border-warning rounded-md p-2">
          {demoNote ?? DEMO_NOTE_FALLBACK}
        </p>
      )}
      <ModelCards models={selection.results} />
      <p className="mt-8 flex flex-wrap gap-4 text-sm">
        <Link href="/prigon" className="text-link underline underline-offset-4 hover:text-link/80">{LANDING_INDEX_LABEL}</Link>
        <Link href="/calculator" className="text-link underline underline-offset-4 hover:text-link/80">{CALC_COST_LABEL}</Link>
      </p>
      <p className="mt-4 text-xs text-muted-foreground">Послугу пригону надає партнер, а не AUTOforYOU.</p>
    </div>
  );
}
