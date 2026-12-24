/** Rating and reviews, shown on the seller page and on the dealer page. */
import { formatDate } from '@/lib/format';
import type { SellerReview } from '@/lib/types';

export function Stars({ value }: { value: number }) {
  const r = Math.max(0, Math.min(5, Math.round(value)));
  return <span role="img" className="text-foreground" aria-label={`Оцінка ${value.toFixed(1)} з 5`}>{'★'.repeat(r)}{'☆'.repeat(5 - r)}</span>;
}

export function Reviews({ reviews }: { reviews: SellerReview[] }) {
  if (reviews.length === 0) return null;
  return (
    <section className="mt-8">
      <h2 className="font-medium text-foreground mb-3">Відгуки</h2>
      <ul className="space-y-3">
        {reviews.map((r, i) => (
          <li key={i} className="bg-card border border-border rounded-xl p-4 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Stars value={r.rating} />
              <span className="text-foreground font-medium">{r.author_name}</span>
              <span className="text-muted-foreground text-xs">{formatDate(r.created_at)}</span>
            </div>
            {r.text && <p className="mt-1 text-foreground whitespace-pre-line wrap-anywhere">{r.text}</p>}
          </li>
        ))}
      </ul>
    </section>
  );
}
