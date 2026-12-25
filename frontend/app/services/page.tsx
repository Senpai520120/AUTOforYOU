import type { Metadata } from 'next';
import Link from 'next/link';
import {
  AppWindow, Car, CircleDot, Flame, Fuel, Gauge, Gem, Hammer, Paintbrush, Ruler, Sparkles, SprayCan, SunDim,
  Truck, Wrench, Zap, type LucideIcon,
} from 'lucide-react';
import JsonLd from '@/components/seo/JsonLd';
import { Button } from '@/components/shadcn/button';
import TopMasters from '@/components/services/TopMasters';
import Breadcrumbs from '@/components/ui/Breadcrumbs';
import ErrorState from '@/components/ui/ErrorState';
import { breadcrumbLd } from '@/lib/jsonld';
import { HOME_LABEL, SERVICES_LABEL } from '@/lib/labels';
import { buildMetadata } from '@/lib/seo';
import { serverGet } from '@/lib/server-api';
import type { ServiceCategory } from '@/lib/services';
import { isModuleEnabled } from '@/lib/site-settings';
import { ICON_STROKE } from '@/lib/utils';

export const dynamic = 'force-dynamic';

export const metadata: Metadata = buildMetadata({
  title: 'Майстри та автопослуги',
  description: 'Малярні та кузовні роботи, автоелектрики, СТО, детейлінг, шиномонтаж: оберіть майстра у своєму місті.',
  path: '/services',
});

/** Names stored in ServiceCategory.icon; an unknown one (added in the admin) gets the wrench. */
const ICONS: Record<string, LucideIcon> = {
  'app-window': AppWindow, car: Car, 'circle-dot': CircleDot, flame: Flame, fuel: Fuel, gauge: Gauge, gem: Gem,
  hammer: Hammer, paintbrush: Paintbrush, ruler: Ruler, sparkles: Sparkles, 'spray-can': SprayCan,
  'sun-dim': SunDim, truck: Truck, wrench: Wrench, zap: Zap,
};

export default async function ServicesPage() {
  const [categories, feedEnabled] = await Promise.all([
    serverGet<ServiceCategory[]>('/api/v1/services/categories/'),
    isModuleEnabled('service_feed'),
  ]);
  const crumbs = [{ name: HOME_LABEL, path: '/' }, { name: SERVICES_LABEL, path: '/services' }];
  return (
    <div className="mx-auto max-w-4xl">
      <JsonLd data={breadcrumbLd(crumbs)} />
      <Breadcrumbs crumbs={crumbs} />
      <h1 className="mb-2 mt-4 text-2xl font-medium text-foreground">Майстри та автопослуги</h1>
      <p className="mb-6 text-sm text-muted-foreground">
        Оберіть, що потрібно зробити з авто, порівняйте майстрів і залиште заявку.{' '}
        <Link href="/me/master" className="text-link underline">Ви майстер? Заповніть профіль</Link>
      </p>
      {feedEnabled && (
        <Button asChild className="mb-6 w-full sm:w-auto">
          <Link href="/services/request">Опублікувати заявку для всіх майстрів</Link>
        </Button>
      )}
      {categories === null ? <ErrorState error={null} /> : (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3" data-testid="service-categories">
          {categories.map(c => {
            const Icon = ICONS[c.icon] ?? Wrench;
            return (
              <li key={c.id}>
                <Link href={`/services/${c.slug}`}
                  className="flex h-full flex-col gap-2 rounded-xl border border-border bg-card p-4 transition hover:border-primary hover:shadow-md">
                  <Icon className="size-6 text-link" strokeWidth={ICON_STROKE} aria-hidden="true" />
                  <span className="font-medium text-foreground">{c.name}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      <TopMasters onServices />
    </div>
  );
}
