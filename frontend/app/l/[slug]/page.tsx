import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { Check, Info, TriangleAlert } from 'lucide-react';
import LeadCta from '@/components/leads/LeadCta';
import LeadForm from '@/components/leads/LeadForm';
import LandingVisitTracker from '@/components/landing/LandingVisitTracker';
import { Badge } from '@/components/shadcn/badge';
import { Card, CardContent } from '@/components/shadcn/card';
import { ExclusionsList, formatNoteDate } from '@/components/ui/CalcNotes';
import ErrorState from '@/components/ui/ErrorState';
import { formatUah, formatUsd } from '@/lib/format';
import { getAdLanding } from '@/lib/landings';
import { buildMetadata } from '@/lib/seo';
import { DEMO_NOTE_FALLBACK, getDemoNote } from '@/lib/site-config';
import type { AdLanding } from '@/lib/types';
import { ICON_STROKE } from '@/lib/utils';

// Data comes from the API, which is not reachable during `npm run build`.
export const dynamic = 'force-dynamic';

type Params = { params: Promise<{ slug: string }> };

/** Shown only when the API is down: the owner's title is unknown then. */
const FALLBACK_TITLE = 'Пригон авто з США';

export async function generateMetadata({ params }: Params): Promise<Metadata> {
  const { slug } = await params;
  const result = await getAdLanding(slug);
  const page = result.status === 'ok' ? result.data : null;
  // Ad pages are reached only from ads: never indexed, not in the sitemap.
  return buildMetadata({
    title: page?.title ?? FALLBACK_TITLE,
    description: page?.subtitle || page?.title || FALLBACK_TITLE,
    path: `/l/${slug}`,
    noindex: true,
  });
}

function Price({ price, demoNote }: { price: NonNullable<AdLanding['price']>; demoNote: string | null }) {
  return (
    <Card data-testid="ad-price">
      <CardContent>
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <h2 className="font-medium text-xl text-card-foreground">{price.vehicle}, {price.year} — «під ключ»</h2>
          <Badge variant="outline" data-testid="ad-estimate" className="border-warning bg-warning/15 text-foreground font-medium">
            <Info strokeWidth={ICON_STROKE} aria-hidden="true" />
            Орієнтовно
          </Badge>
        </div>
        <p className="text-4xl font-medium tabular-nums text-foreground" data-testid="ad-total-usd">{formatUsd(price.total_usd, 0)}</p>
        <p className="mt-1 text-base tabular-nums text-muted-foreground">{formatUah(price.total_uah, 0)}</p>
        {price.is_demo && (
          <p className="mt-3 flex items-start gap-2 text-sm text-foreground bg-warning/15 border border-warning rounded-md p-2">
            <TriangleAlert className="size-4 mt-0.5 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
            {demoNote ?? DEMO_NOTE_FALLBACK}
          </p>
        )}
        {price.rates_valid_from && (
          <p className="mt-3 text-xs text-muted-foreground">Ставки діють з {formatNoteDate(price.rates_valid_from)}.</p>
        )}
        <ExclusionsList items={price.exclusions} />
      </CardContent>
    </Card>
  );
}

export default async function AdLandingPage({ params }: Params) {
  const { slug } = await params;
  const result = await getAdLanding(slug);
  if (result.status === 'notfound') notFound();

  if (result.status === 'error') {
    return (
      <div className="max-w-2xl mx-auto">
        <h1 className="text-2xl font-medium text-foreground mb-6">{FALLBACK_TITLE}</h1>
        <ErrorState error={null} />
      </div>
    );
  }

  const page = result.data;
  const demoNote = page.price?.is_demo ? await getDemoNote() : null;
  return (
    <div className="max-w-2xl mx-auto space-y-8">
      <header>
        <h1 className="text-balance text-2xl md:text-4xl font-medium text-foreground">{page.title}</h1>
        {page.subtitle && <p className="mt-3 text-lg text-muted-foreground">{page.subtitle}</p>}
      </header>

      <ul className="space-y-2" data-testid="ad-benefits">
        {page.benefits.map((benefit, i) => (
          <li key={i} className="flex items-start gap-2 text-foreground">
            <Check className="size-5 mt-0.5 shrink-0 text-link" strokeWidth={ICON_STROKE} aria-hidden="true" />
            {benefit}
          </li>
        ))}
      </ul>

      {page.price && <Price price={page.price} demoNote={demoNote} />}

      <LeadCta />

      <LeadForm source="ad_landing" vehicleLabel={page.price?.vehicle} />

      <p className="text-xs text-muted-foreground">Послугу пригону надає партнер, а не AUTOforYOU.</p>

      <LandingVisitTracker />
    </div>
  );
}
