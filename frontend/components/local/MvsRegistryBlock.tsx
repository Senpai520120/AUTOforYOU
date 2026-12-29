'use client';
import { useEffect, useState } from 'react';
import { apiGet } from '@/api/client';
import { useAuth } from '@/lib/auth-context';
import { formatDate } from '@/lib/format';

type Details = {
  in_registry: boolean;
  first_record_year: number | null;
  operations_count: number;
  year_matches: boolean | null;
  fuel_matches: boolean | null;
  engine_matches: boolean | null;
};
/** The seller hid the VIN: buyers get a verdict only. */
type Verdict = { verdict: 'matches' | 'differs' | 'not_found' };

type Summary = { available: false } | ({
  available: true;
  can_see_operations: boolean;
  loaded_years: number[];
  slice_date: string;
  source_url: string;
  license: string;
  license_url: string;
} & (Details | Verdict));

interface Operation {
  date: string;
  operation: string;
  make: string;
  model: string;
  year: number | null;
  engine_cc: number | null;
  fuel: string;
}

export const NOT_IN_REGISTRY_NOTE =
  '«Немає в реєстрі» не означає, що з авто є проблема: дані неповні й оновлюються із затримкою.';

const VERDICTS = {
  matches: 'Перевірено за реєстром: дані збігаються',
  differs: 'Перевірено за реєстром: є розбіжності',
  not_found: 'Перевірено за реєстром: немає в реєстрі',
} as const;

const MATCHES = [
  ['year_matches', 'Рік випуску'],
  ['fuel_matches', 'Паливо'],
  ['engine_matches', 'Об’єм двигуна'],
] as const;

function Findings({ data }: { data: Details }) {
  if (!data.in_registry) return <p className="font-medium">Авто з цим VIN немає в реєстрі</p>;
  return (
    <>
      <p className="font-medium">Авто з цим VIN є в реєстрі</p>
      <ul className="mt-2 space-y-1">
        <li>Перший запис у завантажених даних: {data.first_record_year} рік</li>
        <li>Операцій реєстрації: {data.operations_count}</li>
        {MATCHES.filter(([key]) => data[key] !== null).map(([key, label]) => (
          <li key={key}>{label}: {data[key] ? 'збігається з оголошенням' : 'не збігається з оголошенням'}</li>
        ))}
      </ul>
    </>
  );
}

function Operations({ listingId }: { listingId: number }) {
  const [rows, setRows] = useState<Operation[] | null>(null);
  const [failed, setFailed] = useState(false);

  const load = () => {
    setFailed(false);
    apiGet<{ results: Operation[] }>(`/api/v1/local/listings/${listingId}/registry/operations/`)
      .then((d) => setRows(d.results))
      .catch(() => setFailed(true));
  };

  if (!rows) {
    return (
      <div className="mt-2">
        <button type="button" onClick={load} className="min-h-11 text-link underline underline-offset-4">
          Показати всі операції
        </button>
        {failed && <p role="alert" className="text-destructive">Не вдалося завантажити операції. Спробуйте ще раз.</p>}
      </div>
    );
  }
  return (
    <div className="mt-3 overflow-x-auto">
      <table className="w-full tabular-nums">
        <caption className="pb-1 text-left text-muted-foreground">Бачите лише ви та модератори</caption>
        <thead>
          <tr className="text-left">
            <th scope="col" className="py-1 pr-3 font-medium">Дата</th>
            <th scope="col" className="py-1 pr-3 font-medium">Операція (код МВС)</th>
            <th scope="col" className="py-1 font-medium">Авто</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-border align-top">
              <td className="py-1.5 pr-3 whitespace-nowrap">{formatDate(r.date)}</td>
              <td className="py-1.5 pr-3">{r.operation}</td>
              <td className="py-1.5">
                {[r.make, r.model, r.year, r.engine_cc && `${r.engine_cc} см³`, r.fuel.toLowerCase()]
                  .filter(Boolean).join(', ')}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Task 9.62: what the open MVS registry knows about the car from the listing. Public — without VIN and
 * without
 * operation dates. No VIN, the registry not loaded, or an API error — no block.
 */
export default function MvsRegistryBlock({ listingId }: { listingId: number }) {
  const { user, loading } = useAuth();
  const [data, setData] = useState<Summary | null>(null);

  useEffect(() => {
    // the answer differs for the owner, so it waits until the session is known
    if (loading) return;
    let cancelled = false;
    apiGet<Summary>(`/api/v1/local/listings/${listingId}/registry/`)
      .then((d) => { if (!cancelled) setData(d); })
      .catch(() => { if (!cancelled) setData(null); });
    return () => { cancelled = true; };
  }, [listingId, loading, user]);

  if (!data?.available) return null;

  return (
    <section data-testid="mvs-registry" aria-labelledby="mvs-registry-title" className="mt-8">
      <h2 id="mvs-registry-title" className="mb-3 text-lg font-medium text-foreground">
        Реєстрації за відкритим реєстром МВС
      </h2>
      <div className="rounded-xl border bg-card p-4 text-sm text-foreground">
        {'verdict' in data ? <p className="font-medium">{VERDICTS[data.verdict]}</p> : <Findings data={data} />}
        <p className="mt-3 text-muted-foreground">{NOT_IN_REGISTRY_NOTE}</p>
        <p className="mt-1 text-muted-foreground">
          Джерело:{' '}
          <a href={data.source_url} target="_blank" rel="noopener noreferrer" className="text-link underline underline-offset-4">
            відкриті дані МВС на data.gov.ua
          </a>
          , ліцензія{' '}
          <a href={data.license_url} target="_blank" rel="noopener noreferrer" className="text-link underline underline-offset-4">
            {data.license}
          </a>
          . Завантажені роки: {data.loaded_years.join(', ')} (дані по {formatDate(data.slice_date)}); операцій за інші роки тут немає.
        </p>
        {data.can_see_operations && 'in_registry' in data && data.in_registry && <Operations listingId={listingId} />}
      </div>
    </section>
  );
}
