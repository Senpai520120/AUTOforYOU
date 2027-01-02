import type { Metadata } from 'next';
import MediaImage from '@/components/ui/MediaImage';
import { notFound } from 'next/navigation';
import DirectMessageButton from '@/components/messaging/DirectMessageButton';
import JsonLd from '@/components/seo/JsonLd';
import BookingPicker from '@/components/services/BookingPicker';
import JobsDone from '@/components/services/JobsDone';
import MasterPhone from '@/components/services/MasterPhone';
import RequestForm from '@/components/services/RequestForm';
import ReviewList from '@/components/services/ReviewList';
import SaveMasterButton from '@/components/services/SaveMasterButton';
import SavedMastersProvider from '@/components/services/SavedMastersProvider';
import SavesCount from '@/components/services/SavesCount';
import VerifiedMark from '@/components/services/VerifiedMark';
import WorkCards from '@/components/services/WorkCards';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import { breadcrumbLd, proLd } from '@/lib/jsonld';
import { HOME_LABEL, SERVICES_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { serverFind } from '@/lib/server-api';
import { PRO_KIND_LABELS, priceFromLabel, type ProDetail } from '@/lib/services';

export const dynamic = 'force-dynamic';

type Props = { params: Promise<{ id: string }> };

function getPro(id: string) {
  return /^\d{1,18}$/.test(id) ? serverFind<ProDetail>(`/api/v1/services/pros/${id}/`) : Promise.resolve(null);
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { id } = await params;
  const pro = await getPro(id).catch(() => null);
  if (!pro) return { title: 'Майстра не знайдено' };
  const services = pro.services.map(s => s.category_name).join(', ');
  return buildMetadata({
    title: `${pro.display_name} — ${pro.city_name}`,
    description: `${services}. ${pro.city_name}.`,
    path: `/services/pro/${pro.id}`,
  });
}

export default async function ProPage({ params }: Props) {
  const { id } = await params;
  const pro = await getPro(id);
  if (!pro) notFound();
  const crumbs = [
    { name: HOME_LABEL, path: '/' }, { name: SERVICES_LABEL, path: '/services' },
    { name: pro.display_name, path: `/services/pro/${pro.id}` },
  ];
  // Structured data never names a person, only a company (car service).
  const ldCrumbs = pro.kind === 'sto' ? crumbs : [...crumbs.slice(0, 2), { ...crumbs[2], name: 'Майстер' }];
  const facts = [
    pro.kind && PRO_KIND_LABELS[pro.kind], [pro.city_name, pro.region_name].filter(Boolean).join(', '),
    pro.works_on_site && 'Виїжджає до клієнта',
  ].filter(Boolean);
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <JsonLd data={[breadcrumbLd(ldCrumbs), proLd(pro)]} />
      <Breadcrumbs crumbs={crumbs} />
      <header className="rounded-xl border border-border bg-card p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-2xl font-medium text-foreground">{pro.display_name}</h1>
          {pro.is_verified && <VerifiedMark />}
        </div>
        <p className="text-sm text-muted-foreground">{facts.join(' · ')}</p>
        <SavedMastersProvider ids={[pro.id]}>
        <p className="flex flex-wrap gap-x-3 text-sm empty:hidden">
          {pro.rating_count > 0 && (
            <span className="font-medium text-foreground">★ {pro.rating_avg} · відгуків: {pro.rating_count}</span>
          )}
          <SavesCount proId={pro.id} initial={pro.saves_count} />
          <JobsDone pro={pro} />
        </p>
        {pro.address && <p className="mt-1 text-sm text-foreground">{pro.address}</p>}
        {pro.schedule && <p className="text-sm text-muted-foreground">{pro.schedule}</p>}
        <div className="mt-3 flex flex-wrap items-start gap-2">
          {pro.accepts_messages && <DirectMessageButton target={{ master: pro.id }} name={pro.display_name} />}
          {pro.has_phone && <MasterPhone proId={pro.id} />}
          <SaveMasterButton proId={pro.id} />
        </div>
        </SavedMastersProvider>
      </header>

      <section aria-labelledby="pro-prices">
        <h2 id="pro-prices" className="mb-2 text-lg font-medium text-foreground">Послуги та ціни</h2>
        <ul className="divide-y divide-border rounded-xl border border-border bg-card">
          {pro.services.map(s => (
            <li key={s.category} className="flex flex-wrap justify-between gap-2 px-4 py-3 text-sm">
              <span className="text-foreground">{s.category_name}</span>
              <span className="text-muted-foreground">{priceFromLabel(s)}</span>
            </li>
          ))}
        </ul>
      </section>

      {pro.description && (
        <section aria-labelledby="pro-about">
          <h2 id="pro-about" className="mb-2 text-lg font-medium text-foreground">Про майстра</h2>
          <p className="whitespace-pre-line text-sm text-foreground">{pro.description}</p>
        </section>
      )}

      {pro.photos.length > 0 && (
        <section aria-labelledby="pro-works">
          <h2 id="pro-works" className="mb-2 text-lg font-medium text-foreground">Роботи</h2>
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {pro.photos.map(photo => (
              <li key={photo.id}>
                <figure>
                  <a href={photo.image} target="_blank" rel="noopener"
                    className="relative block aspect-square overflow-hidden rounded-lg bg-secondary">
                    <MediaImage src={photo.thumbnail} alt={photo.caption || 'Фото роботи'} fill
                      sizes="(min-width: 640px) 240px, 50vw" className="object-cover" />
                  </a>
                  {photo.caption && <figcaption className="mt-1 text-xs text-muted-foreground">{photo.caption}</figcaption>}
                </figure>
              </li>
            ))}
          </ul>
        </section>
      )}

      {pro.works.length > 0 && (
        <section aria-labelledby="pro-before-after">
          <h2 id="pro-before-after" className="mb-2 text-lg font-medium text-foreground">До та після</h2>
          <WorkCards works={pro.works} />
        </section>
      )}

      <BookingPicker proId={pro.id} hasPhone={pro.has_phone} />

      <section aria-labelledby="pro-request" className="rounded-xl border border-border bg-card p-4">
        <h2 id="pro-request" className="mb-3 text-lg font-medium text-foreground">Залишити заявку</h2>
        <RequestForm proId={pro.id} offers={pro.services} />
      </section>

      <section aria-labelledby="pro-reviews">
        <h2 id="pro-reviews" className="mb-2 text-lg font-medium text-foreground">Відгуки</h2>
        <ReviewList proId={pro.id} />
      </section>
    </div>
  );
}
