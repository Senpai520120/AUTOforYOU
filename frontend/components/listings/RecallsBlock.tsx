'use client';
import { useEffect, useState } from 'react';
import { apiGet } from '@/api/client';
import { recallSystem } from '@/lib/recall-systems';

export interface Recall {
  campaign: string;
  component: string;
  summary: string;
  report_date: string | null;
  url: string;
}

interface RecallsResponse {
  count: number;
  results: Recall[];
}

export const RECALLS_CAPTION =
  'Відкликання цієї моделі у США. Чи усунено на цьому авто, перевіряйте за VIN на nhtsa.gov';

function formatDate(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(`${iso}T00:00:00`);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString('uk-UA');
}

/**
 * Задача 9.61: кампанії відкликання NHTSA за маркою/моделлю/роком (не за VIN).
 * Немає даних, помилка API або вимкнений провайдер — блоку немає, сторінка рендериться як завжди.
 */
export default function RecallsBlock({ make, model, year }: { make: string; model: string; year: number }) {
  const [data, setData] = useState<RecallsResponse | null>(null);

  useEffect(() => {
    let cancelled = false;
    const q = new URLSearchParams({ make, model, year: String(year) });
    apiGet<RecallsResponse>(`/api/v1/vehicles/recalls/?${q.toString()}`)
      .then((d) => { if (!cancelled) setData(d); })
      .catch(() => { if (!cancelled) setData(null); });
    return () => { cancelled = true; };
  }, [make, model, year]);

  if (!data || !Array.isArray(data.results) || data.results.length === 0) return null;

  return (
    <section data-testid="recalls-block" aria-labelledby="recalls-title" className="mt-8">
      <h2 id="recalls-title" className="mb-1 text-lg font-bold text-foreground">
        Відкликання у США: {data.count}
      </h2>
      <p className="mb-3 text-sm text-muted-foreground">{RECALLS_CAPTION}</p>
      <ul className="divide-y rounded-xl border bg-card text-sm">
        {data.results.map((r) => (
          <li key={r.campaign} className="flex flex-col gap-1 p-4">
            <span className="font-semibold text-foreground">{recallSystem(r.component)}</span>
            <span className="text-muted-foreground">
              {formatDate(r.report_date)}
              {r.report_date ? ' · ' : ''}
              <a
                href={r.url}
                target="_blank"
                rel="nofollow noopener noreferrer"
                className="inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80"
              >
                {r.campaign}
              </a>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
