import type { Metadata } from 'next';
import Link from 'next/link';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import ModelCards from '@/components/landing/ModelCards';
import { getLandingHub, getLandingList, getSelections } from '@/lib/landings';
import { DEMO_NOTE_FALLBACK, getDemoNote } from '@/lib/site-config';
import { isHowItWorksPublished } from '@/lib/content';
import { CALC_COST_LABEL, HOME_LABEL, HOW_IT_WORKS_LABEL, LANDING_INDEX_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { breadcrumbLd } from '@/lib/jsonld';
import JsonLd from '@/components/seo/JsonLd';
import Breadcrumbs from '@/components/ui/Breadcrumbs';

export const dynamic = 'force-dynamic';

const TITLE = 'Пригон авто з США: моделі та орієнтовна ціна під ключ';

export async function generateMetadata(): Promise<Metadata> {
  const list = await getLandingList();
  return buildMetadata({
    title: TITLE,
    description: 'Моделі авто, які популярно пригонять з США, і орієнтовна вартість пригону під ключ для кожної.',
    path: '/prigon',
    // Порожній список або збій API не індексуються.
    noindex: !list || list.length === 0,
  });
}

export default async function LandingIndexPage() {
  const [hub, howItWorksOn, demoNote, selections] = await Promise.all([
    getLandingHub(), isHowItWorksPublished(), getDemoNote(), getSelections(),
  ]);
  const list = hub?.results ?? null;
  const crumbs = [{ name: HOME_LABEL, path: '/' }, { name: LANDING_INDEX_LABEL, path: '/prigon' }];
  return (
    <div className="max-w-3xl mx-auto px-4 py-10">
      <JsonLd data={breadcrumbLd(crumbs)} />
      <Breadcrumbs crumbs={crumbs} />
      <h1 className="text-2xl font-medium text-foreground mt-4 mb-6">{LANDING_INDEX_LABEL}</h1>
      {hub?.intro && <p className="mb-6 text-muted-foreground whitespace-pre-line" data-testid="landing-index-intro">{hub.intro}</p>}
      {list?.some((l) => l.is_demo) && (
        <p className="mb-4 text-sm text-foreground bg-warning/15 border border-warning rounded-md p-2" data-testid="landing-index-demo">
          {demoNote ?? DEMO_NOTE_FALLBACK}
        </p>
      )}

      {list === null && <ErrorState error={null} />}
      {list !== null && list.length === 0 && (
        <div data-testid="landing-index-empty"><EmptyState title="Сторінки моделей скоро з'являться" /></div>
      )}
      {list !== null && list.length > 0 && <ModelCards models={list} />}

      {selections.length > 0 && (
        <nav className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm" aria-label="Підбірки" data-testid="landing-selections">
          {selections.map((x) => (
            <Link key={x.slug} href={`/prigon/selection/${x.slug}`} className="inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80">
              {x.title}
            </Link>
          ))}
        </nav>
      )}

      <p className="mt-8 flex flex-wrap gap-4 text-sm">
        {howItWorksOn && <Link href="/how-it-works" className="text-link underline underline-offset-4 hover:text-link/80">{HOW_IT_WORKS_LABEL}</Link>}
        <Link href="/calculator" className="text-link underline underline-offset-4 hover:text-link/80" data-testid="prigon-link-calculator">{CALC_COST_LABEL}</Link>
      </p>
      <p className="mt-4 text-xs text-muted-foreground">Послугу пригону надає партнер, а не AUTOforYOU.</p>
    </div>
  );
}
