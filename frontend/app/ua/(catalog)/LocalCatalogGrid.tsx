import Link from 'next/link';
import LocalSortSelect from '@/components/local/LocalSortSelect';
import { CarFront, CircleAlert } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';
import EmptyState from '@/components/ui/EmptyState';
import { countActiveFilters } from '@/lib/local-filters';
import LocalListingCard from '@/components/local/LocalListingCard';
import type { LocalCatalogResponse, LocalListing } from '@/lib/types';
import { listingsCount } from '@/lib/plural';
import LinkPending from '@/components/ui/LinkPending';
import { pageHref, pageWindow, type SearchParams } from '@/lib/server-api';

/**
 * Server component. It used to be a client grid that loaded data
 * in useEffect — the robot got an empty grid, although the sitemap promised it
 * pages with listings.
 *
 * data === null means the API did not respond: we show this separately from
 * «нічого не знайдено», otherwise a failure would look like an empty catalog.
 */
export default function LocalCatalogGrid({
  data,
  params,
  page = 1,
  postingEnabled = false,
}: {
  postingEnabled?: boolean;
  /** Normalized page number (page.tsx). */
  page?: number;
  data: LocalCatalogResponse<LocalListing> | null;
  params: SearchParams;
}) {
  if (data === null) {
    return (
      <div className="flex items-center justify-center gap-2 py-12 text-center text-muted-foreground">
        <CircleAlert className="size-5 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
        Не вдалося завантажити оголошення. Спробуйте оновити сторінку пізніше.
      </div>
    );
  }

  if (data.results.length === 0) {
    const filtered = countActiveFilters((k) => params[k]) > 0;
    const offerRadius = Boolean(params.city) && !params.radius_km;
    return (
      <div data-testid="ua-empty">
        <EmptyState
          icon={<CarFront className="size-10" strokeWidth={ICON_STROKE} aria-hidden="true" />}
          title={filtered ? 'За вашими фільтрами нічого не знайдено' : 'Оголошень не знайдено'}
          hint={!filtered ? 'Поки що тут порожньо.' : postingEnabled
            ? 'Змініть фільтри або натисніть «Зберегти пошук»: повідомимо, коли з’явиться таке авто.'
            : 'Спробуйте змінити фільтри або скинути їх.'}
          action={offerRadius
            ? { label: 'Шукати в радіусі 100 км', href: pageHref('/ua', { ...params, radius_km: '100' }, 1) }
            : filtered ? { label: 'Скинути фільтри', href: '/ua' } : undefined}
        />
        {offerRadius && (
          <p className="mt-3 text-center text-sm">
            <Link href="/ua" className="font-medium text-link underline underline-offset-4 hover:text-link/80">Скинути фільтри</Link>
          </p>
        )}
        <p className="mt-3 text-center text-sm text-muted-foreground">
          <Link href="/calculator" className="font-medium text-link underline underline-offset-4 hover:text-link/80">Порахувати пригон з США</Link>
          {postingEnabled && (
            <>
              {' '}або{' '}
              <Link href="/local/new" className="font-medium text-link underline underline-offset-4 hover:text-link/80">
                додайте своє оголошення
              </Link>
            </>
          )}
        </p>
      </div>
    );
  }

  // Page size is not a constant (10-C4): a page that has a `next` is full, so its length is the page size;
  // without `next` this is the last page.
  const currentPage = page;
  const totalPages = data.next ? Math.ceil(data.count / data.results.length) : currentPage;

  return (
    <div>
      {data.search_similar && params.search && (
        <p role="status" className="mb-3 text-sm text-foreground">
          Точних збігів немає. Показуємо схожі результати для «{params.search}».
        </p>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <p className="text-sm text-muted-foreground">Знайдено: {listingsCount(data.count)}</p>
        <LocalSortSelect />
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
        {data.results.map((l, i) => (
          <LocalListingCard key={l.id} listing={l} priority={i === 0} />
        ))}
      </div>

      {totalPages > 1 && (
        <nav aria-label="Пагінація" className="mt-8 flex justify-center gap-2 flex-wrap">
          {pageWindow(currentPage, totalPages).map((p, i) => p === null ? (
            <span key={`gap-${i}`} aria-hidden="true" className="inline-flex items-center px-1 text-sm text-muted-foreground">…</span>
          ) : (
            <Link
              key={p}
              href={pageHref('/ua', params, p)}
              aria-current={p === currentPage ? 'page' : undefined}
              className={`relative inline-flex items-center justify-center min-w-11 min-h-11 px-3 rounded-md text-sm font-medium border transition-colors ${
                p === currentPage
                  ? 'bg-primary text-primary-foreground border-primary'
                  : 'border-border bg-card text-foreground hover:bg-secondary'
              }`}
            >
              {p}
              <LinkPending />
            </Link>
          ))}
        </nav>
      )}
    </div>
  );
}
