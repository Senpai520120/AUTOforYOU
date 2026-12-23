import Link from 'next/link';
import LocalListingCard from '@/components/local/LocalListingCard';
import type { HomeListings } from '@/lib/home-listings';

const MAX_CARDS = 8;

/**
 * Newest local listings on the home page (13.18). Shown only from the threshold the owner sets in the admin:
 * an almost empty feed looks worse than none.
 */
export default function FreshListings({ listings, minCount }: { listings: HomeListings | null; minCount?: number | null }) {
  if (!listings || !minCount || listings.count < minCount || listings.items.length === 0) return null;
  return (
    <section aria-labelledby="fresh-heading" data-testid="home-fresh-listings">
      <h2 id="fresh-heading" className="mb-6 text-2xl font-medium text-foreground">Свіжі оголошення по Україні</h2>
      <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {listings.items.slice(0, MAX_CARDS).map(l => (
          <li key={l.id}><LocalListingCard listing={l} /></li>
        ))}
      </ul>
      <Link href="/ua" className="mt-4 inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80">
        Дивитися всі{listings.exact ? ` ${listings.count}` : ''}
      </Link>
    </section>
  );
}
