'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useRequireAuth } from '@/lib/use-require-auth';
import { localApi, type ListingStats, type StatsDay, type StatsMetric, type StatsPeriod } from '@/api/local';
import LoadingState from '@/components/ui/LoadingState';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import ErrorState from '@/components/ui/ErrorState';
import { formatDate, formatNumber } from '@/lib/format';

const METRICS: { key: StatsMetric; label: string; hint: string }[] = [
  {
    key: 'views',
    label: 'Перегляди',
    hint: 'Відкриття сторінки оголошення: один відвідувач — раз на добу. Ваші перегляди та боти не рахуються.',
  },
  {
    key: 'phone_reveals',
    label: 'Покази телефону',
    hint: 'Натискання «Показати телефон». Чи був після цього дзвінок, сайт не знає.',
  },
  { key: 'dialogs', label: 'Нові діалоги', hint: 'Покупці, які вперше написали вам щодо цього оголошення.' },
  {
    key: 'favorites_added',
    label: 'Додано в обране',
    hint: 'Скільки разів оголошення зберегли. Прибирання з обраного числа не зменшує.',
  },
];

function change(period: StatsPeriod, metric: StatsMetric): string {
  if (!period.previous) return '';
  const diff = period.current[metric] - period.previous[metric];
  if (diff === 0) return `Стільки ж, як за попередні ${period.days} днів.`;
  const sign = diff > 0 ? '+' : '−';
  return `${sign}${formatNumber(Math.abs(diff))} до попередніх ${period.days} днів.`;
}

/** Bars for the eyes only: the same numbers are in the table for screen readers. */
function Bars({ days, metric }: { days: StatsDay[]; metric: StatsMetric }) {
  const max = Math.max(1, ...days.map((day) => day[metric] ?? 0));
  return (
    <div aria-hidden="true">
      <div className="mt-3 flex h-16 items-end gap-px border-b border-border">
        {days.map((day) => {
          const value = day[metric];
          const date = formatDate(day.date);
          return value === null ? (
            <div key={day.date} title={`${date}: немає даних`} className="h-full min-w-0 flex-1 border border-dashed border-border" />
          ) : (
            <div key={day.date} title={`${date}: ${value}`} className="flex h-full min-w-0 flex-1 items-end">
              <div className="w-full rounded-t-sm bg-link" style={{ height: `${(value / max) * 100}%` }} />
            </div>
          );
        })}
      </div>
      <div className="mt-1 flex justify-between gap-2 text-xs text-muted-foreground">
        <span>{formatDate(days[0].date)}</span>
        <span>{formatDate(days[days.length - 1].date)}</span>
      </div>
    </div>
  );
}

export default function ListingStatsPage() {
  const { user, loading } = useRequireAuth();
  const { id } = useParams<{ id: string }>();
  const [stats, setStats] = useState<ListingStats | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [length, setLength] = useState(7);

  const load = useCallback(() => {
    setError(null);
    localApi.myListingStats(Number(id)).then(setStats).catch(setError);
  }, [id]);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  if (loading || !user) return <LoadingState />;

  const period = stats?.periods.find((item) => item.days === length);
  const days = stats?.days.slice(-length) ?? [];

  return (
    <div className="max-w-3xl mx-auto">
      <CabinetBackLink href="/me/local-listings" label="Мої оголошення" />
      <h1 className="text-2xl font-medium text-foreground">Статистика оголошення</h1>

      {error ? (
        <div className="mt-4"><ErrorState error={error} onRetry={load} /></div>
      ) : !stats || !period ? (
        <LoadingState />
      ) : (
        <>
          <p className="mt-1 break-words text-muted-foreground">
            <Link href={`/local/${stats.id}`} className="hover:text-link">{stats.title}</Link>
          </p>

          <div role="group" aria-label="Період" className="mt-4 flex gap-2">
            {stats.periods.map((item) => (
              <button
                key={item.days}
                type="button"
                aria-pressed={item.days === length}
                onClick={() => setLength(item.days)}
                className="rounded-lg border border-input px-3 py-1.5 text-sm text-foreground hover:bg-muted aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-primary-foreground"
              >
                {item.days} днів
              </button>
            ))}
          </div>
          <p className="mt-2 text-sm text-muted-foreground">
            Дні за київським часом, сьогоднішній ще триває. Дані є з {formatDate(stats.data_since)};
            пунктиром позначені дні, за які їх немає.
            {!period.previous && ' Порівняти ще нема з чим: попередній період пораховано не повністю.'}
          </p>

          <ul className="mt-4 grid gap-4 sm:grid-cols-2">
            {METRICS.map((metric) => (
              <li key={metric.key} data-testid={`stat-${metric.key}`} className="min-w-0 rounded-xl border border-border bg-card p-4">
                <h2 className="text-sm font-medium text-muted-foreground">{metric.label}</h2>
                <p className="text-2xl font-medium text-foreground">{formatNumber(period.current[metric.key])}</p>
                {period.previous && <p className="text-sm text-foreground">{change(period, metric.key)}</p>}
                {/* Four empty charts of a new ad say nothing the zeros do not. */}
                {days.some((day) => day[metric.key]) && <Bars days={days} metric={metric.key} />}
                <p className="mt-2 text-xs text-muted-foreground">{metric.hint}</p>
              </li>
            ))}
          </ul>

          {/* The wrapper is hidden, not the table: a table ignores the 1px width of sr-only. */}
          <div className="sr-only">
            <table>
              <caption>Показники по днях за {length} днів</caption>
              <thead>
                <tr>
                  <th scope="col">Дата</th>
                  {METRICS.map((metric) => <th key={metric.key} scope="col">{metric.label}</th>)}
                </tr>
              </thead>
              <tbody>
                {days.map((day) => (
                  <tr key={day.date}>
                    <th scope="row">{formatDate(day.date)}</th>
                    {METRICS.map((metric) => <td key={metric.key}>{day[metric.key] ?? 'немає даних'}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {stats.tips.length > 0 && (
            <section aria-labelledby="stats-tips" className="mt-6 rounded-xl border border-border bg-card p-4">
              <h2 id="stats-tips" className="font-medium text-foreground">На що звернути увагу</h2>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-foreground">
                {stats.tips.map((tip) => <li key={tip.code}>{tip.text}</li>)}
              </ul>
              <Link href={`/local/${stats.id}/edit`} className="mt-3 inline-block text-sm text-link hover:underline">
                Редагувати оголошення
              </Link>
            </section>
          )}
        </>
      )}
    </div>
  );
}
