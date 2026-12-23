import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import Link from 'next/link';
import ErrorState from '@/components/ui/ErrorState';
import LeadForm from '@/components/leads/LeadForm';
import LeadCta from '@/components/leads/LeadCta';
import LandingCalc from '@/components/landing/LandingCalc';
import LandingMobileBar, { LANDING_FORM_ID } from '@/components/landing/LandingMobileBar';
import LandingVisitTracker from '@/components/landing/LandingVisitTracker';
import { isHowItWorksPublished } from '@/lib/content';
import { getDemoNote } from '@/lib/site-config';
import { calculatorHref, getLanding, getLandingList, similarLandings } from '@/lib/landings';
import { CALC_COST_LABEL, HOME_LABEL, HOW_IT_WORKS_LABEL, LANDING_INDEX_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { breadcrumbLd, faqLd, landingCarLd } from '@/lib/jsonld';
import JsonLd from '@/components/seo/JsonLd';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import SimilarModels from '@/components/landing/SimilarModels';
import ModelFacts from '@/components/landing/ModelFacts';
import ModelFaq from '@/components/landing/ModelFaq';
import { budgetFrom } from '@/lib/format';
import PriceTable from '@/components/calculator/PriceTable';

// Дані з API: без force-dynamic Next пререндерить сторінку під час build, коли backend недоступний.
// Кеш запиту — LANDING_REVALIDATE_SECONDS (lib/landings.ts).
export const dynamic = 'force-dynamic';

type Params = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Params): Promise<Metadata> {
  const { slug } = await params;
  const result = await getLanding(slug);
  const path = `/prigon/${slug}`;
  // Немає сторінки або збій API: метадані без даних і noindex (сама сторінка — 404 або помилка).
  if (result.status !== 'ok') {
    return buildMetadata({
      title: LANDING_INDEX_LABEL,
      description: 'Пригон авто з США під ключ: орієнтовний розрахунок вартості.',
      path,
      noindex: true,
    });
  }
  const p = result.data;
  return buildMetadata({
    title: p.meta_title || `Пригон ${p.make} ${p.model} з США — ціна під ключ`,
    description: p.meta_description || p.intro || `Орієнтовна вартість пригону ${p.make} ${p.model} з США під ключ.`,
    path,
  });
}

export default async function LandingPage({ params }: Params) {
  const { slug } = await params;
  const result = await getLanding(slug);
  if (result.status === 'notfound') notFound();

  if (result.status === 'error') {
    return (
      <div className="max-w-3xl mx-auto px-4 py-10" data-testid="landing-error">
        <h1 className="text-2xl font-medium text-foreground mb-6">{LANDING_INDEX_LABEL}</h1>
        <ErrorState error={null} />
      </div>
    );
  }

  const p = result.data;
  const label = `${p.make} ${p.model}`.trim();
  const crumbs = [
    { name: HOME_LABEL, path: '/' }, { name: LANDING_INDEX_LABEL, path: '/prigon' },
    { name: label, path: `/prigon/${p.slug}` },
  ];
  // null (API недоступне) — просто без блоку.
  const [landingList, howItWorksOn, demoNote] = await Promise.all([getLandingList(), isHowItWorksPublished(), getDemoNote()]);
  const faq = p.faq ?? [];
  const similar = similarLandings(landingList, p.slug, p.make);
  return (
    <div className="max-w-3xl mx-auto px-4 py-10 pb-28 md:pb-10 space-y-8">
      <JsonLd data={[breadcrumbLd(crumbs), faqLd(faq), landingCarLd(p)].filter((d) => d !== null)} />
      <Breadcrumbs crumbs={crumbs} />
      <header>
        <h1 className="text-balance text-2xl md:text-4xl font-medium text-foreground" data-testid="landing-h1">{p.h1}</h1>
        {p.intro && <p className="mt-3 text-lg text-muted-foreground whitespace-pre-line">{p.intro}</p>}
      </header>

      <ModelFacts page={p} />

      <LandingCalc calculation={p.calculation} termText={p.typical_term_text} includedText={p.included_text} demoNote={demoNote} />

      {p.price_table && <PriceTable table={p.price_table} demoNote={demoNote} />}

      {/* На мобільних є липка панель (LandingMobileBar), тут кнопка для десктопа. */}
      <LeadCta className="hidden md:inline-flex" />

      {p.description && <p className="text-sm text-muted-foreground whitespace-pre-line">{p.description}</p>}

      <ModelFaq items={faq} />

      <nav className="flex flex-wrap gap-x-6 gap-y-2 text-sm" aria-label="Корисні посилання">
        <Link href={calculatorHref(p.calculation.inputs)} className="text-link underline underline-offset-4 hover:text-link/80" data-testid="landing-calc-link">
          {CALC_COST_LABEL} під ваші параметри
        </Link>
        {howItWorksOn && <Link href="/how-it-works" className="text-link underline underline-offset-4 hover:text-link/80">{HOW_IT_WORKS_LABEL}</Link>}
        <Link href="/prigon" className="text-link underline underline-offset-4 hover:text-link/80">Інші моделі</Link>
      </nav>

      <SimilarModels models={similar} />

      <section id={LANDING_FORM_ID} className="scroll-mt-4">
        <LeadForm source="landing" landingSlug={p.slug} vehicleLabel={label}
          defaultBudgetUsd={budgetFrom(p.calculation.total_usd_full ?? p.calculation.total_usd)} />
      </section>

      <p className="text-xs text-muted-foreground" data-testid="landing-disclaimer">
        Послугу пригону надає партнер, а не AUTOforYOU.
      </p>

      <LandingMobileBar />
      <LandingVisitTracker />
    </div>
  );
}
