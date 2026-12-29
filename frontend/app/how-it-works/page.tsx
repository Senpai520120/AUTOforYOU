import Breadcrumbs from '@/components/ui/Breadcrumbs';
import type { Metadata } from 'next';
import Link from 'next/link';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import PopularModels from '@/components/landing/PopularModels';
import FaqBlock from '@/components/content/FaqBlock';
import RouteSteps from '@/components/content/RouteSteps';
import { getHowItWorks } from '@/lib/content';
import { getLandingList } from '@/lib/landings';
import { getSiteConfig } from '@/lib/site-config';
import { partnerPhrase } from '@/lib/site-settings';
import { HOW_IT_WORKS_LABEL, HOW_IT_WORKS_SOON, CALC_COST_LABEL, HOME_LABEL, LANDING_INDEX_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { breadcrumbLd } from '@/lib/jsonld';
import JsonLd from '@/components/seo/JsonLd';

// Data from the API: without force-dynamic Next prerenders an empty page during build.
export const dynamic = 'force-dynamic';

const DESCRIPTION =
  'Як відбувається пригон авто з аукціонів США: від заявки та торгів до доставки, розмитнення і видачі авто в Україні.';

export async function generateMetadata(): Promise<Metadata> {
  const data = await getHowItWorks();
  return buildMetadata({
    title: HOW_IT_WORKS_LABEL,
    description: DESCRIPTION,
    path: '/how-it-works',
    // An empty page or an API failure is not indexed.
    noindex: data?.published !== true,
  });
}

const CRUMBS = [{ name: HOME_LABEL, path: '/' }, { name: HOW_IT_WORKS_LABEL, path: '/how-it-works' }];

export default async function HowItWorksPage() {
  const data = await getHowItWorks();
  const models = data?.published ? await getLandingList() : null;
  const settings = data?.published ? await getSiteConfig() : null;

  return (
    <div className="max-w-3xl mx-auto">
      {data?.published && (
        <JsonLd data={breadcrumbLd(CRUMBS)} />
      )}
      <Breadcrumbs crumbs={CRUMBS} />
      <h1 className="mt-4 mb-6 text-2xl font-medium text-foreground">{HOW_IT_WORKS_LABEL}</h1>

      {data === null && <ErrorState error={null} />}

      {data !== null && !data.published && (
        <div data-testid="how-it-works-empty">
          <EmptyState title={HOW_IT_WORKS_SOON} />
        </div>
      )}

      {data?.published && (
        <>
          <RouteSteps
            titleAs="h2"
            listTestId="import-steps"
            itemTestId="import-step"
            steps={data.steps.map(step => ({ title: step.title, meta: step.duration, text: step.description }))}
          />

          <FaqBlock items={data.faq} testId="faq-block" />

          <PopularModels models={models} />

          <div className="mt-12 flex flex-col gap-3 border-t border-border pt-8 sm:flex-row sm:items-center sm:gap-6">
            <Link
              href="/calculator"
              className="inline-flex min-h-11 items-center justify-center rounded-md bg-primary px-6 font-medium text-primary-foreground transition-colors hover:bg-primary/90"
            >
              {CALC_COST_LABEL}
            </Link>
            <p className="text-sm text-muted-foreground">
              Заявку на підбір авто можна залишити одразу після розрахунку.
            </p>
          </div>

          {models !== null && models.length > 0 && (
            <p className="mt-6 text-sm">
              <Link href="/prigon" className="text-link underline" data-testid="how-link-prigon">{LANDING_INDEX_LABEL}: моделі та орієнтовна ціна</Link>
            </p>
          )}
          <p className="mt-6 text-xs text-muted-foreground" data-testid="how-partner-phrase">{partnerPhrase(settings?.partner_name)}.</p>
        </>
      )}
    </div>
  );
}
