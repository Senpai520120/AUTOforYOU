import Link from 'next/link';
import ProCard from '@/components/services/ProCard';
import { SERVICES_LABEL } from '@/lib/labels';
import { serverGet } from '@/lib/server-api';
import type { ProCardData } from '@/lib/services';
import { isModuleEnabled } from '@/lib/site-settings';
import type { PaginatedResponse } from '@/lib/types';

const SHOWN = 3;
const GOOD_RATING = 4;

const bestMasters = async (query = '') =>
  (await serverGet<PaginatedResponse<ProCardData>>(`/api/v1/services/pros/${query}`, 300))?.results.slice(0, SHOWN) ?? [];

/**
 * For a visitor who came for a car: masters are useful with the car they already have. The API gives the best rated
 * first. `cityId` is the city of the filters; without masters there, the best of the whole country are shown.
 * On the page of the masters itself (`onServices`) the invitation and the link to that page are left out.
 */
export default async function TopMasters({ cityId, onServices = false }: { cityId?: string; onServices?: boolean }) {
  if (!(await isModuleEnabled('services'))) return null;
  const inCity = cityId && /^\d{1,9}$/.test(cityId) ? await bestMasters(`?city=${cityId}`) : [];
  const pros = inCity.length > 0 ? inCity : await bestMasters();
  if (pros.length === 0) return null;
  const allGood = pros.every(p => p.rating_count > 0 && Number(p.rating_avg) >= GOOD_RATING);
  return (
    <section aria-labelledby="top-masters" className="mt-10" data-testid="top-masters">
      <h2 id="top-masters" className="text-lg font-medium text-foreground">
        {allGood ? 'Майстри з хорошими відгуками' : onServices ? 'Майстри на сайті' : SERVICES_LABEL}
      </h2>
      {!onServices && (
        <p className="mt-1 text-sm text-muted-foreground">
          Вже маєте авто? Знайдіть майстра для ремонту, діагностики чи догляду.
        </p>
      )}
      <div className="mt-4 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {pros.map(pro => <ProCard key={pro.id} pro={pro} heading="h3" />)}
      </div>
      {!onServices && (
        <Link href="/services" className="mt-3 inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80">
          Усі майстри та послуги
        </Link>
      )}
    </section>
  );
}
