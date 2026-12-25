/** 9.9: the server part shared by the make, model and city pages of the private catalogue. */
import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound, permanentRedirect } from 'next/navigation';
import { CarFront, CircleAlert } from 'lucide-react';
import LocalListingCard from '@/components/local/LocalListingCard';
import JsonLd from '@/components/seo/JsonLd';
import TopMasters from '@/components/services/TopMasters';
import { Button } from '@/components/shadcn/button';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import { isC2CEnabled, requireC2C } from '@/lib/c2c';
import {
  canonicalParams, carName, decodeParams, getHub, hubFilters, hubHeading, hubPath, hubText, hubTitle,
  type Hub, type HubParams,
} from '@/lib/hubs';
import { breadcrumbLd, itemListLd } from '@/lib/jsonld';
import { CATALOG_LABEL, HOME_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { buildQuery, serverGet, type SearchParams } from '@/lib/server-api';
import type { LocalListing, PaginatedResponse } from '@/lib/types';
import { ICON_STROKE } from '@/lib/utils';

/** Query filters are ignored here: the canonical address is the page itself, so they add nothing to the index. */
export async function hubMetadata(params: HubParams): Promise<Metadata> {
  const result = await getHub(decodeParams(params));
  if (result.status !== 'ok' || !(await isC2CEnabled())) {
    return { title: CATALOG_LABEL, robots: { index: false } };
  }
  const { hub } = result;
  return buildMetadata({
    title: hubTitle(hub),
    description: hubText(hub),
    path: hubPath(canonicalParams(hub)),
    ownImage: true,
    noindex: !hub.indexable,
  });
}

function crumbsOf(hub: Hub) {
  const make = { name: hub.make.name, path: hubPath({ make: hub.make.slug }) };
  const leaf = hub.model?.name ?? hub.city?.name;
  return [
    { name: HOME_LABEL, path: '/' },
    { name: CATALOG_LABEL, path: '/ua' },
    make,
    ...(leaf ? [{ name: leaf, path: hubPath(canonicalParams(hub)) }] : []),
  ];
}

function Neighbours({ title, links }: { title: string; links: { href: string; label: string; count: number }[] }) {
  if (links.length === 0) return null;
  return (
    <nav aria-label={title} className="mt-8">
      <h2 className="mb-3 text-lg font-medium text-foreground">{title}</h2>
      <ul className="flex flex-wrap gap-2">
        {links.map((l) => (
          <li key={l.href}>
            {/* No prefetch in lists: every link would spend the nginx page limit (9.75). */}
            <Link href={l.href} prefetch={false}
              className="inline-flex min-h-11 items-center gap-2 rounded-md border border-border bg-card px-3 text-sm text-foreground hover:bg-secondary">
              {l.label}
              <span className="text-muted-foreground">{l.count}</span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function neighboursOf(hub: Hub) {
  const make = hub.make.slug;
  const models = hub.models
    .filter((m) => m.slug !== hub.model?.slug)
    .map((m) => ({ href: hubPath({ make, model: m.slug }), label: `${hub.make.name} ${m.name}`, count: m.count }));
  const namesakes = (name: string) => hub.cities.filter((c) => c.name === name).length > 1;
  const current = hub.city && hubPath(canonicalParams(hub));
  const cities = hub.cities
    .map((c) => ({
      href: hubPath({ make, region: c.region_slug, city: c.slug }),
      label: namesakes(c.name) ? `${c.name}, ${c.region_name}` : c.name,
      count: c.count,
    }))
    .filter((c) => c.href !== current);
  return { models, cities };
}

export default async function HubPage({ params, searchParams }: { params: HubParams; searchParams: SearchParams }) {
  const asked = decodeParams(params);
  const result = await getHub(asked);
  if (result.status === 'notfound') notFound();
  if (result.status === 'error') {
    return (
      <div data-testid="hub-error">
        <h1 className="mb-6 text-2xl font-medium text-foreground">{CATALOG_LABEL}</h1>
        <ErrorState error={null} />
      </div>
    );
  }
  await requireC2C();

  const { hub } = result;
  const canonical = hubPath(canonicalParams(hub));
  // Another spelling of a make, a model or a city: one permanent address for it.
  if (hubPath(asked) !== canonical) {
    permanentRedirect(`${canonical}${buildQuery(searchParams, Object.keys(searchParams))}`);
  }

  const filters = hubFilters(hub);
  const data = await serverGet<PaginatedResponse<LocalListing>>(`/api/v1/local/listings/?${filters}`);
  const ads = data?.results ?? [];
  const crumbs = crumbsOf(hub);
  const { models, cities } = neighboursOf(hub);
  const list = itemListLd(ads.map((l) => ({ name: `${l.make} ${l.model} ${l.year}`, path: `/local/${l.id}` })));

  return (
    <div>
      <JsonLd data={[breadcrumbLd(crumbs), ...(list ? [list] : [])]} />
      <Breadcrumbs crumbs={crumbs} />
      <h1 className="mt-4 break-words text-2xl font-medium text-foreground">{hubHeading(hub)}</h1>
      <p className="mt-2 max-w-3xl text-sm text-muted-foreground" data-testid="hub-text">{hubText(hub)}</p>
      <div className="mt-4">
        <Button asChild variant="outline">
          <Link href={`/ua?${filters}`}>Відкрити в каталозі з фільтрами</Link>
        </Button>
      </div>

      <div className="mt-6">
        {data === null ? (
          <p className="flex items-center justify-center gap-2 py-12 text-center text-muted-foreground">
            <CircleAlert className="size-5 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
            Не вдалося завантажити оголошення. Спробуйте оновити сторінку пізніше.
          </p>
        ) : ads.length === 0 ? (
          <>
            <EmptyState
              icon={<CarFront className="size-10" strokeWidth={ICON_STROKE} aria-hidden="true" />}
              title="Оголошень не знайдено"
              hint={`Подивіться інші авто в каталозі: ${carName(hub)} зараз ніхто не продає.`}
              action={{ label: 'До каталогу', href: '/ua' }}
            />
            <p className="mt-3 text-center text-sm">
              <Link href="/calculator" className="font-medium text-link underline underline-offset-4 hover:text-link/80">
                Порахувати пригон з США
              </Link>
            </p>
          </>
        ) : (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {ads.map((l, i) => <LocalListingCard key={l.id} listing={l} priority={i === 0} />)}
          </div>
        )}
      </div>

      <Neighbours title={`Моделі ${hub.make.name}`} links={models} />
      <Neighbours title={`${hub.make.name}: міста`} links={cities} />
      <TopMasters cityId={hub.city ? String(hub.city.id) : undefined} />
    </div>
  );
}
