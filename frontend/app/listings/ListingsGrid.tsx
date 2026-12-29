import Link from 'next/link';
import ListingCard from '@/components/listings/ListingCard';
import type { Listing, PaginatedResponse } from '@/lib/types';
import LinkPending from '@/components/ui/LinkPending';
import { pageHref, type SearchParams } from '@/lib/server-api';
import { Car } from 'lucide-react';

/**
 * Server component. It used to load data in useEffect, so the robot
 * saw an empty grid, while sitemap.ts on the server collected the same
 * listings and promised the search engine their addresses.
 */
export default function ListingsGrid({
  data,
  params,
  page = 1,
}: {
  data: PaginatedResponse<Listing> | null;
  params: SearchParams;
  /** Normalized page number (page.tsx). */
  page?: number;
}) {
  if (data === null) {
    return (
      <div className="text-center py-16">
        <p className="text-muted-foreground">Не вдалося завантажити список оголошень.</p>
        <p className="text-muted-foreground text-sm mt-1">Спробуйте оновити сторінку пізніше.</p>
      </div>
    );
  }

  if (data.results.length === 0) {
    return (
      <div className="text-center py-20">
        <Car className="mx-auto mb-4 size-10 text-muted-foreground" strokeWidth={1.5} aria-hidden="true" />
        <p className="text-muted-foreground text-lg">Оголошень не знайдено</p>
        <p className="text-muted-foreground text-sm mt-1">Спробуйте змінити фільтри</p>
        <Link href="/listings" className="mt-4 inline-flex min-h-11 items-center font-medium text-link underline underline-offset-4 hover:text-link/80">
          Скинути фільтри
        </Link>
      </div>
    );
  }

  const currentPage = page;

  return (
    <>
      <p className="text-sm text-muted-foreground mb-4">Знайдено: {data.count}</p>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-5">
        {data.results.map((l, i) => (
          <ListingCard key={l.id} listing={l} priority={i === 0} />
        ))}
      </div>

      {(data.next || data.previous) && (
        <nav aria-label="Пагінація" className="flex justify-center gap-4 mt-8">
          {data.previous && (
            <Link
              href={pageHref('/listings', params, currentPage - 1)}
              className="relative px-4 py-2 border border-input rounded-lg hover:border-link/50 transition-colors text-sm"
            >
              ← Назад
              <LinkPending />
            </Link>
          )}
          {data.next && (
            <Link
              href={pageHref('/listings', params, currentPage + 1)}
              className="relative px-4 py-2 border border-input rounded-lg hover:border-link/50 transition-colors text-sm"
            >
              Далі →
              <LinkPending />
            </Link>
          )}
        </nav>
      )}
    </>
  );
}
