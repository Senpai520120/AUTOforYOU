import Link from 'next/link';
import { SERVICES_LABEL } from '@/lib/labels';
import { serverGet } from '@/lib/server-api';
import type { CatalogCity, ServiceCategory } from '@/lib/services';
import { isModuleEnabled } from '@/lib/site-settings';

/** Categories that have masters: in the car's city when it is known, otherwise anywhere. None = no block. */
export default async function MastersLinks({ cityId, className = 'mx-auto max-w-6xl' }: { cityId?: number; className?: string }) {
  if (!(await isModuleEnabled('services'))) return null;
  const [categories, cities] = await Promise.all([
    serverGet<ServiceCategory[]>('/api/v1/services/categories/', 600),
    cityId ? serverGet<CatalogCity[]>('/api/v1/services/cities/', 600) : null,
  ]);
  const city = cityId ? cities?.find(c => c.id === cityId) : undefined;
  if (cityId && !city) return null;
  const shown = (categories ?? []).filter(c => (city ? city.categories.includes(c.slug) : c.pros_count > 0));
  if (shown.length === 0) return null;
  return (
    <nav aria-labelledby="masters-links" className={`mt-8 ${className}`} data-testid="masters-links">
      <h2 id="masters-links" className="mb-1 text-lg font-medium text-foreground">
        {city ? `${SERVICES_LABEL}: ${city.name}` : SERVICES_LABEL}
      </h2>
      <ul className="flex flex-wrap gap-x-6">
        {shown.map(c => (
          <li key={c.id}>
            <Link
              href={city ? `/services/${c.slug}?city=${city.id}` : `/services/${c.slug}`}
              className="inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80"
            >
              {c.name}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
