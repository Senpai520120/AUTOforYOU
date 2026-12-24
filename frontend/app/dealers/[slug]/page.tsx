import { cache } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import { dealerPath } from '@/api/dealers';
import DealerPhone from '@/components/dealers/DealerPhone';
import PartnerBadge from '@/components/dealers/PartnerBadge';
import LocalListingCard from '@/components/local/LocalListingCard';
import DirectMessageButton from '@/components/messaging/DirectMessageButton';
import ReportButton from '@/components/reports/ReportButton';
import JsonLd from '@/components/seo/JsonLd';
import { Reviews, Stars } from '@/components/trust/SellerReputation';
import EmptyState from '@/components/ui/EmptyState';
import { isC2CEnabled } from '@/lib/c2c';
import { INTERNAL_API_URL, internalHeaders } from '@/lib/config.server';
import { breadcrumbLd, dealerLd } from '@/lib/jsonld';
import { DEALER_NOT_FOUND, VERIFIED_DEALER_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { publicMedia } from '@/lib/server-api';
import type { PublicDealer } from '@/lib/types';

// The page follows every change of the salon and its ads; the backend is absent during the build.
export const dynamic = 'force-dynamic';

type Params = Promise<{ slug: string }>;
type Search = Promise<{ page?: string | string[] }>;

type Loaded = { kind: 'ok'; dealer: PublicDealer } | { kind: 'not-found' } | { kind: 'error' };

const loadDealer = cache(async (slug: string, page: number): Promise<Loaded> => {
  if (!/^[a-z0-9_-]{1,100}$/i.test(slug) || !(await isC2CEnabled())) return { kind: 'not-found' };
  try {
    const res = await fetch(`${INTERNAL_API_URL}${dealerPath(slug, page)}`, { headers: internalHeaders(), cache: 'no-store' });
    if (res.status === 404) return { kind: 'not-found' };
    if (!res.ok) return { kind: 'error' };
    return { kind: 'ok', dealer: publicMedia((await res.json()) as PublicDealer) };
  } catch {
    return { kind: 'error' };
  }
});

function pageNumber(raw: string | string[] | undefined): number {
  const n = Number(Array.isArray(raw) ? raw[0] : raw);
  return Number.isInteger(n) && n > 1 ? n : 1;
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const data = await loadDealer((await params).slug, 1);
  if (data.kind !== 'ok') {
    return buildMetadata({ title: DEALER_NOT_FOUND, description: DEALER_NOT_FOUND, path: '/ua', noindex: true });
  }
  const d = data.dealer;
  return buildMetadata({
    title: `${d.name} — автосалон, ${d.city_name}`,
    description: `Автосалон ${d.name} (${d.city_name}): авто в наявності та відгуки на AUTOforYOU`,
    path: `/dealers/${d.slug}`,
    noindex: d.active_listings_count === 0,
  });
}

export default async function DealerPage({ params, searchParams }: { params: Params; searchParams: Search }) {
  const { slug } = await params;
  let page = pageNumber((await searchParams).page);
  let data = await loadDealer(slug, page);
  // ?page= past the last page is 404 in the API: show the first one instead of «not found».
  if (data.kind === 'not-found' && page > 1) {
    page = 1;
    data = await loadDealer(slug, 1);
  }

  if (data.kind === 'not-found') notFound();
  if (data.kind === 'error') {
    return (
      <div className="max-w-3xl mx-auto px-4 py-10">
        <div role="alert" className="bg-destructive/10 border border-destructive/40 rounded-xl p-8 text-center text-sm text-destructive">
          Не вдалося завантажити сторінку автосалону. Спробуйте оновити сторінку пізніше.
        </div>
      </div>
    );
  }

  const d = data.dealer;
  const { results, next, previous } = d.listings;
  return (
    <div className="max-w-6xl mx-auto px-4 py-8">
      <JsonLd data={[dealerLd(d), breadcrumbLd([
        { name: 'Головна', path: '/' }, { name: 'Авто в Україні', path: '/ua' }, { name: d.name, path: `/dealers/${d.slug}` },
      ])]} />
      <section data-testid="dealer-profile" className="bg-card border border-border rounded-xl p-5">
        <div className="flex flex-wrap items-center gap-3">
          {d.logo && (
            <div className="relative size-20 shrink-0 overflow-hidden rounded-lg border border-border bg-background">
              <Image src={d.logo} alt={`Логотип ${d.name}`} fill sizes="80px" className="object-contain" />
            </div>
          )}
          <div className="min-w-0">
            <h1 className="text-xl font-medium text-foreground wrap-anywhere">{d.name}</h1>
            <span data-testid="verified-dealer" className="text-xs bg-link/10 text-link px-1.5 py-0.5 rounded font-medium">
              ✓ {VERIFIED_DEALER_LABEL}
            </span>
            {d.is_partner && <div className="mt-1"><PartnerBadge explain /></div>}
          </div>
          <ReportButton sellerId={d.seller_id} className="ml-auto" />
        </div>
        <dl className="mt-3 grid gap-1 text-sm wrap-anywhere">
          <div className="flex flex-wrap gap-x-2">
            <dt className="text-muted-foreground">Місто:</dt>
            <dd>{d.city_name}{d.region_name && `, ${d.region_name}`}</dd>
          </div>
          {d.address && (
            <div className="flex flex-wrap gap-x-2">
              <dt className="text-muted-foreground">Адреса:</dt>
              <dd>{d.address}</dd>
            </div>
          )}
          {d.working_hours && (
            <div className="flex flex-wrap gap-x-2">
              <dt className="text-muted-foreground">Графік роботи:</dt>
              <dd>{d.working_hours}</dd>
            </div>
          )}
        </dl>
        {d.description && <p className="mt-3 text-sm text-foreground whitespace-pre-line wrap-anywhere">{d.description}</p>}
        <div className="mt-4 flex flex-wrap items-start gap-3">
          {d.has_phone && <DealerPhone slug={d.slug} />}
          {d.accepts_messages && <DirectMessageButton target={{ seller: d.seller_id }} name={d.name} ownerId={d.seller_id} />}
        </div>
        <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
          <span>Активних оголошень: {d.active_listings_count}</span>
          <span>Підтверджених угод: {d.deal_count}</span>
          {d.avg_rating !== null && (
            <span data-testid="seller-rating" className="flex items-center gap-1">
              <Stars value={d.avg_rating} /> {d.avg_rating.toFixed(1)}
            </span>
          )}
        </div>
      </section>

      <section className="mt-8">
        <h2 className="font-medium text-foreground mb-3">Авто в наявності</h2>
        {results.length === 0 ? (
          <EmptyState title="Активних оголошень зараз немає" action={{ label: 'Відкрити каталог', href: '/ua' }} />
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {results.map((l) => <LocalListingCard key={l.id} listing={l} />)}
          </div>
        )}
        {(previous || next) && (
          <nav aria-label="Сторінки" className="mt-6 flex justify-center gap-3 text-sm">
            {previous && <Link className="text-link hover:underline" href={`/dealers/${d.slug}?page=${page - 1}`}>← Попередня</Link>}
            <span className="text-muted-foreground">Сторінка {page}</span>
            {next && <Link className="text-link hover:underline" href={`/dealers/${d.slug}?page=${page + 1}`}>Наступна →</Link>}
          </nav>
        )}
      </section>

      <Reviews reviews={d.reviews} />
    </div>
  );
}
