import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import JsonLd from '@/components/seo/JsonLd';
import ProCard from '@/components/services/ProCard';
import SaveMasterButton from '@/components/services/SaveMasterButton';
import SavedMastersProvider from '@/components/services/SavedMastersProvider';
import { Button } from '@/components/shadcn/button';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import EmptyState from '@/components/ui/EmptyState';
import ErrorState from '@/components/ui/ErrorState';
import { breadcrumbLd } from '@/lib/jsonld';
import { HOME_LABEL, SERVICES_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { isModuleEnabled } from '@/lib/site-settings';
import { fetchPaginated, pageHref, serverGet, type SearchParams } from '@/lib/server-api';
import type { CatalogCity, ProCardData, ServiceCategory } from '@/lib/services';
import type { PaginatedResponse } from '@/lib/types';
import NumberInput from '@/components/forms/NumberInput';

export const dynamic = 'force-dynamic';

const FILTERS = ['category', 'city', 'verified', 'on_site', 'max_price', 'min_rating', 'sort', 'page'] as const;

type Props = { params: Promise<{ category: string }>; searchParams: Promise<SearchParams> };

async function load(slug: string, search: SearchParams) {
  const [categories, cities] = await Promise.all([
    serverGet<ServiceCategory[]>('/api/v1/services/categories/'),
    serverGet<CatalogCity[]>('/api/v1/services/cities/'),
  ]);
  const category = categories?.find(c => c.slug === slug);
  // The API did not answer: no 404, the category may well exist.
  if (categories && !category) notFound();
  const inCategory = (cities ?? []).filter(c => c.categories.includes(slug));
  const city = inCategory.find(c => String(c.id) === search.city);
  return { category, cities: inCategory, city };
}

export async function generateMetadata({ params, searchParams }: Props): Promise<Metadata> {
  const [{ category: slug }, search] = await Promise.all([params, searchParams]);
  const { category, city } = await load(slug, search);
  const title = [category?.name ?? SERVICES_LABEL, city?.name].filter(Boolean).join(' — ');
  return buildMetadata({
    title,
    description: `${title}: майстри, ціни «від» і відгуки. Залиште заявку на сайті.`,
    // Only the city is a page of its own; other filters and pages point at it.
    path: city ? `/services/${slug}?city=${city.id}` : `/services/${slug}`,
    noindex: !category || category.pros_count === 0,
  });
}

export default async function ServiceCategoryPage({ params, searchParams }: Props) {
  const [{ category: slug }, search] = await Promise.all([params, searchParams]);
  const { category, cities } = await load(slug, search);
  if (!category) return <ErrorState error={null} />;

  const query = { ...search, category: slug };
  const [{ data, page }, feedEnabled] = await Promise.all([
    fetchPaginated<PaginatedResponse<ProCardData>>('/api/v1/services/pros/', query, FILTERS),
    isModuleEnabled('service_feed'),
  ]);
  const path = `/services/${slug}`;
  const crumbs = [
    { name: HOME_LABEL, path: '/' }, { name: SERVICES_LABEL, path: '/services' }, { name: category.name, path },
  ];
  const value = (name: string) => (typeof search[name] === 'string' ? (search[name] as string) : '');

  return (
    <div className="mx-auto max-w-3xl">
      <JsonLd data={breadcrumbLd(crumbs)} />
      <Breadcrumbs crumbs={crumbs} />
      <h1 className="mb-4 mt-4 text-2xl font-medium text-foreground">{category.name}</h1>

      <form action={path} className="mb-6 grid gap-3 rounded-xl border border-border bg-card p-4 sm:grid-cols-3">
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Місто</span>
          <select name="city" defaultValue={value('city')} className={FIELD_CLASS}>
            <option value="">Усі міста</option>
            {cities.map(c => <option key={c.id} value={c.id}>{c.name} ({c.region_name})</option>)}
          </select>
        </label>
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Ціна до, грн</span>
          <NumberInput plain name="max_price" integer min={0} defaultValue={value('max_price')} className={FIELD_CLASS} />
        </label>
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Сортування</span>
          <select name="sort" defaultValue={value('sort')} className={FIELD_CLASS}>
            <option value="">За рейтингом</option>
            <option value="price">Спочатку дешевші</option>
            <option value="new">Спочатку нові</option>
          </select>
        </label>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" name="verified" value="1" defaultChecked={value('verified') === '1'} className="size-4" />
          Лише перевірені
        </label>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" name="on_site" value="1" defaultChecked={value('on_site') === '1'} className="size-4" />
          Виїжджає до клієнта
        </label>
        <Button type="submit">Показати</Button>
      </form>

      {data === null ? <ErrorState error={null} /> : data.results.length === 0 ? (
        <>
          <EmptyState title="Майстрів за цими умовами поки немає"
            hint={feedEnabled ? 'Опублікуйте заявку: її побачать майстри, які надають цю послугу.' : undefined}
            action={feedEnabled
              ? { label: 'Опублікувати заявку', href: '/services/request' }
              : { label: 'Усі послуги', href: '/services' }} />
          <p className="mt-4 text-center text-sm text-muted-foreground">
            <Link href="/me/master" className="text-link underline">Ви майстер? Заповніть профіль</Link>
          </p>
        </>
      ) : (
        <SavedMastersProvider ids={data.results.map(pro => pro.id)}>
          <ul className="space-y-3">
            {data.results.map(pro => (
              <li key={pro.id}><ProCard pro={pro} actions={<SaveMasterButton proId={pro.id} />} /></li>
            ))}
          </ul>
        </SavedMastersProvider>
      )}
      {data && (data.previous || data.next) && (
        <nav aria-label="Сторінки" className="mt-6 flex justify-between text-sm">
          {data.previous ? <Link href={pageHref(path, search, page - 1)} className="text-link underline">← Попередні</Link> : <span />}
          {data.next && <Link href={pageHref(path, search, page + 1)} className="text-link underline">Наступні →</Link>}
        </nav>
      )}
    </div>
  );
}
