import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import Link from 'next/link';
import { Button } from '@/components/shadcn/button';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import JsonLd from '@/components/seo/JsonLd';
import CaseCards from '@/components/home/CaseCards';
import { findCases, getCases } from '@/lib/content';
import { CALC_COST_LABEL, CASES_LABEL, HOME_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { breadcrumbLd } from '@/lib/jsonld';

// API data: without force-dynamic Next would prerender at build time, when the backend is unreachable.
export const dynamic = 'force-dynamic';

export async function generateMetadata(): Promise<Metadata> {
  return buildMetadata({
    title: CASES_LABEL,
    description: 'Приклади пригону авто з США: сума за розрахунком і фактична.',
    path: '/cases',
    noindex: (await getCases()).length === 0,
  });
}

export default async function CasesPage() {
  const cases = await findCases();
  if (cases.length === 0) notFound();
  const crumbs = [{ name: HOME_LABEL, path: '/' }, { name: CASES_LABEL, path: '/cases' }];
  return (
    <div className="max-w-3xl mx-auto">
      <JsonLd data={breadcrumbLd(crumbs)} />
      <Breadcrumbs crumbs={crumbs} />
      <h1 className="text-2xl font-medium text-foreground mt-4 mb-6">{CASES_LABEL}</h1>
      <CaseCards cases={cases} />
      <Button asChild size="lg" className="mt-8 w-full sm:w-auto">
        <Link href="/calculator">{CALC_COST_LABEL}</Link>
      </Button>
      <p className="mt-4 text-xs text-muted-foreground">Послугу пригону надає партнер, а не AUTOforYOU.</p>
    </div>
  );
}
