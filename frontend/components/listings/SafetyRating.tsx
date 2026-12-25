'use client';
import { useEffect, useState } from 'react';
import { apiGet } from '@/api/client';

interface Rating {
  overall: number;
  front: number | null;
  side: number | null;
  rollover: number | null;
  tested: string;
  url: string;
}

const PARTS: { key: 'front' | 'side' | 'rollover'; label: string }[] = [
  { key: 'front', label: 'Лобове зіткнення' },
  { key: 'side', label: 'Боковий удар' },
  { key: 'rollover', label: 'Стійкість до перекидання' },
];
const MAX_STARS = 5;
/** A worker asks NHTSA, which may take ten seconds and more. */
const ASK_AGAIN_MS = 8000;
const MAX_ASKS = 3;

function Stars({ value }: { value: number }) {
  return (
    <span className="whitespace-nowrap">
      <span aria-hidden="true" className="text-link">{'★'.repeat(value)}{'☆'.repeat(MAX_STARS - value)}</span>{' '}
      {value} з {MAX_STARS}
    </span>
  );
}

/** Stars of the US crash tests for the model and the year. No rating or no answer: no block. */
export default function SafetyRating({ make, model, year }: { make: string; model: string; year: number }) {
  const [rating, setRating] = useState<Rating | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    const query = new URLSearchParams({ make, model, year: String(year) });
    const ask = (left: number) => {
      apiGet<{ rating: Rating | null; pending: boolean }>(`/api/v1/vehicles/safety-rating/?${query}`)
        .then((d) => {
          if (cancelled) return;
          setRating(d.rating);
          if (d.pending && left > 1) timer = window.setTimeout(() => ask(left - 1), ASK_AGAIN_MS);
        })
        .catch(() => { if (!cancelled) setRating(null); });
    };
    ask(MAX_ASKS);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [make, model, year]);

  if (!rating) return null;
  return (
    <section data-testid="safety-rating" aria-labelledby="safety-title" className="mt-8">
      <h2 id="safety-title" className="mb-1 text-lg font-medium text-foreground">
        Безпека за краш-тестами США: <Stars value={rating.overall} />
      </h2>
      <p className="mb-3 text-sm text-muted-foreground">
        Оцінка моделі, а не цього авто. Версія для Європи може відрізнятися.
      </p>
      <div className="rounded-xl border bg-card p-4 text-sm">
        <dl className="grid gap-3 sm:grid-cols-3">
          {PARTS.map(({ key, label }) => {
            const stars = rating[key];
            return stars && (
              <div key={key}>
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="text-foreground"><Stars value={stars} /></dd>
              </div>
            );
          })}
        </dl>
        <a href={rating.url} target="_blank" rel="nofollow noopener noreferrer"
          className="mt-2 inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80">
          Джерело: NHTSA, {rating.tested}
        </a>
      </div>
    </section>
  );
}
