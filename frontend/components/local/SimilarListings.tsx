import LocalListingCard from '@/components/local/LocalListingCard';
import type { LocalListing } from '@/lib/types';

/** «Схожі оголошення» of a private ad page (9.10). `children` go under the cards (a link of the page). */
export default function SimilarListings({ listings, children }: {
  listings: LocalListing[]; children?: React.ReactNode;
}) {
  return (
    <section className="mt-8" aria-labelledby="similar-heading">
      <h2 id="similar-heading" className="mb-3 text-lg font-medium text-foreground">Схожі оголошення</h2>
      {listings.length > 0 ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4" data-testid="similar-listings">
          {listings.map(l => <LocalListingCard key={l.id} listing={l} />)}
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">Схожих оголошень поки немає.</p>
      )}
      {children}
    </section>
  );
}
