'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { ApiError } from '@/api/client';
import { brokerLeadsApi } from '@/api/leads';
import { LEAD_STATUS_LABELS } from '@/lib/labels';
import { getErrorMessage } from '@/lib/errors';
import { formatDateTime, formatDuration, formatUsd, kyivInputValue } from '@/lib/format';
import { pluralUk } from '@/lib/plural';
import { saveFile } from '@/lib/save-file';
import type { BrokerLeadList as BrokerLeadListData, LeadStatus } from '@/lib/types';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import EmptyState from '@/components/ui/EmptyState';
import { ListSkeleton } from '@/components/ui/Skeleton';
import AccessDenied from './AccessDenied';
import LeadStatusBadge from './LeadStatusBadge';

const STATUSES = Object.keys(LEAD_STATUS_LABELS) as LeadStatus[];
const PAGE_SIZE = 20;

function FilterButton({ pressed, onClick, children }: { pressed: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={pressed}
      className={`min-h-11 px-3 py-1 rounded-md text-sm border ${pressed ? 'bg-primary text-primary-foreground border-primary' : 'bg-card text-foreground border-input'}`}>
      {children}
    </button>
  );
}

export default function BrokerLeadList() {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const status = sp.get('status') ?? '';
  const utmSource = sp.get('utm_source') ?? '';
  // Search (name, phone) is personal data: it is kept only in state, not in the page URL.
  const assigned = sp.get('assigned_to') ?? '';
  const reminder = sp.get('reminder') ?? '';
  const page = Math.max(1, Number(sp.get('page') ?? '1') || 1);

  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [utmInput, setUtmInput] = useState(utmSource);
  const [data, setData] = useState<BrokerLeadListData | null>(null);
  const [fetching, setFetching] = useState(true);
  const [forbidden, setForbidden] = useState(false);
  const [failed, setFailed] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState('');

  const exportCsv = async () => {
    setExporting(true);
    setExportError('');
    try {
      saveFile(await brokerLeadsApi.exportCsv(status), `leads-${kyivInputValue(new Date()).slice(0, 10)}.csv`);
    } catch (e) {
      setExportError(getErrorMessage(e));
    } finally {
      setExporting(false);
    }
  };

  const setParams = (patch: Record<string, string>) => {
    const next = new URLSearchParams(sp.toString());
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v); else next.delete(k);
    }
    if (!('page' in patch)) next.delete('page');
    const qs = next.toString();
    router.push(qs ? `${pathname}?${qs}` : pathname);
  };

  useEffect(() => {
    let alive = true;
    setFetching(true);
    setFailed(false);
    brokerLeadsApi.list({
      status, utm_source: utmSource, search, assigned_to: assigned, reminder,
      page: page > 1 ? String(page) : '', page_size: String(PAGE_SIZE),
    })
      .then((d) => { if (alive) setData(d); })
      .catch((e) => {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 403) setForbidden(true);
        else if (e instanceof ApiError && e.status === 404 && page > 1) {
          // The page is beyond the end (the list got shorter or the link is old): show the first one.
          const next = new URLSearchParams(sp.toString());
          next.delete('page');
          router.replace(next.size ? `${pathname}?${next}` : pathname);
        } else setFailed(true);
      })
      .finally(() => { if (alive) setFetching(false); });
    return () => { alive = false; };
  }, [status, utmSource, search, assigned, reminder, page, sp, pathname, router]);

  if (forbidden) return <AccessDenied />;

  const filtered = Boolean(status || utmSource || search || assigned || reminder);
  const resetFilters = () => {
    setSearchInput(''); setSearch(''); setUtmInput('');
    router.push(pathname);
  };

  // The export endpoint filters by status only: the button and the note under it say so.
  const exportLabel = status ? `усі «${LEAD_STATUS_LABELS[status as LeadStatus] ?? status}»` : 'усі заявки';
  const exportIgnoresFilters = Boolean(utmSource || search || assigned || reminder);

  const pages = data ? Math.max(1, Math.ceil(data.count / PAGE_SIZE)) : 1;

  return (
    <div>
      <CabinetBackLink />
      <h1 className="mb-4 text-2xl font-medium text-foreground">Заявки</h1>

      {data && (
        <p data-testid="new-count" className="mb-4 flex items-baseline gap-2 text-sm text-muted-foreground">
          <span className="text-4xl font-medium text-foreground">{data.new_count}</span>
          {pluralUk(data.new_count, { one: 'нова заявка', few: 'нові заявки', many: 'нових заявок' })}
        </p>
      )}
      {data && data.median_response_minutes !== null && (
        <p data-testid="median-response" className="mb-4 text-sm text-muted-foreground">
          Перша відповідь за 30 днів (медіана): <strong className="text-foreground">{formatDuration(data.median_response_minutes)}</strong>
        </p>
      )}

      <div className="flex flex-wrap gap-2 mb-4 min-w-0" role="group" aria-label="Фільтр за статусом">
        <FilterButton pressed={!status} onClick={() => setParams({ status: '' })}>Усі</FilterButton>
        {STATUSES.map((s) => (
          <FilterButton key={s} pressed={status === s} onClick={() => setParams({ status: s })}>
            {LEAD_STATUS_LABELS[s]}
          </FilterButton>
        ))}
      </div>

      <div className="flex flex-wrap gap-2 mb-4 min-w-0" role="group" aria-label="Швидкі фільтри">
        <FilterButton pressed={assigned === 'me'} onClick={() => setParams({ assigned_to: assigned === 'me' ? '' : 'me' })}>
          Мої
        </FilterButton>
        <FilterButton pressed={assigned === 'none'} onClick={() => setParams({ assigned_to: assigned === 'none' ? '' : 'none' })}>
          Без відповідального
        </FilterButton>
        <FilterButton pressed={reminder === 'today'} onClick={() => setParams({ reminder: reminder ? '' : 'today' })}>
          Нагадування на сьогодні
        </FilterButton>
      </div>

      <form method="post" className="flex flex-wrap items-end gap-3 mb-6 min-w-0"
        onSubmit={(e) => { e.preventDefault(); setSearch(searchInput.trim()); setParams({ utm_source: utmInput.trim() }); }}>
        <label className="text-sm text-foreground w-full min-w-0 sm:w-auto">
          <span className="block mb-1">Ім’я, телефон або номер заявки</span>
          <input value={searchInput} onChange={(e) => setSearchInput(e.target.value)} maxLength={100}
            className="min-h-11 border border-input rounded-lg px-3 py-1.5 w-full min-w-0" />
        </label>
        <label className="text-sm text-foreground w-full min-w-0 sm:w-auto">
          <span className="block mb-1">Джерело (utm_source)</span>
          <input value={utmInput} onChange={(e) => setUtmInput(e.target.value)} maxLength={100}
            className="min-h-11 border border-input rounded-lg px-3 py-1.5 w-full min-w-0" />
        </label>
        <button type="submit" className="bg-primary hover:bg-primary/90 text-primary-foreground min-h-11 px-4 py-1.5 rounded-lg text-sm font-medium">
          Знайти
        </button>
        <button type="button" onClick={() => void exportCsv()} disabled={exporting}
          className="inline-flex min-h-11 items-center border border-link text-link hover:bg-link/10 px-4 py-1.5 rounded-lg text-sm font-medium">
          Завантажити CSV: {exportLabel}
        </button>
      </form>
      {exportIgnoresFilters && (
        <p data-testid="export-note" className="-mt-4 mb-6 text-xs text-muted-foreground">
          CSV не враховує пошук, джерело та швидкі фільтри — лише статус.
        </p>
      )}
      {exportError && <p role="alert" className="mb-4 text-sm text-destructive">{exportError}</p>}

      {fetching ? (
        <ListSkeleton />
      ) : failed ? (
        <p role="alert" className="text-destructive bg-destructive/10 border border-destructive/40 rounded-xl p-4">
          Не вдалося завантажити заявки. Спробуйте оновити сторінку.
        </p>
      ) : !data || data.results.length === 0 ? (
        <EmptyState title="Заявок за цими умовами немає"
          action={filtered ? { label: 'Скинути фільтри', onClick: resetFilters } : undefined} />
      ) : (
        <ul className="space-y-3">
          {data.results.map((lead) => (
            <li key={lead.id} data-testid="broker-lead-item">
              <Link href={`/broker/leads/${lead.id}`}
                className="block min-w-0 break-words bg-card border border-border rounded-xl p-4 hover:border-link/50 hover:shadow-sm">
                <div className="flex flex-wrap justify-between items-start gap-2">
                  <div className="min-w-0">
                    <p className="font-mono font-medium text-foreground">
                      {lead.public_id}
                      {lead.duplicate_of && (
                        <span data-testid="lead-duplicate-badge"
                          className="ml-2 align-middle rounded bg-warning/15 px-1.5 py-0.5 font-sans text-xs font-medium text-foreground">
                          Повтор {lead.duplicate_of}
                        </span>
                      )}
                    </p>
                    <p className="text-xs text-muted-foreground">{formatDateTime(lead.created_at)}</p>
                  </div>
                  <LeadStatusBadge status={lead.status} label={lead.status_display} />
                </div>
                {lead.reminder && (
                  <p data-testid="lead-reminder-mark"
                    className={`mt-2 inline-block rounded px-2 py-0.5 text-xs font-medium text-foreground ${lead.reminder.is_due ? 'bg-warning/15' : 'bg-muted'}`}>
                    {lead.reminder.is_due ? 'Час зателефонувати: ' : 'Зателефонувати: '}{formatDateTime(lead.reminder.remind_at)}
                  </p>
                )}
                <p className="mt-2 text-lg font-medium text-foreground break-words">{lead.name}</p>
                <p className="text-sm text-foreground break-all">{lead.phone}</p>
                {lead.car && <p className="text-sm text-muted-foreground break-words">{lead.car}</p>}
                <dl className="mt-3 border-t border-border pt-3 grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-1 text-xs text-muted-foreground">
                  <div><dt className="inline text-muted-foreground">Джерело: </dt><dd data-testid="lead-utm-source" className="inline break-all">{lead.utm_source || 'пряме'}</dd></div>
                  <div><dt className="inline text-muted-foreground">Перша реакція: </dt><dd className="inline">{lead.first_response_at ? formatDateTime(lead.first_response_at) : 'ще немає'}</dd></div>
                  <div><dt className="inline text-muted-foreground">Відповідальний: </dt><dd className="inline break-all">{lead.assigned_to ? lead.assigned_to.name : '—'}</dd></div>
                  {(lead.total_usd_full ?? lead.total_usd) && <div><dt className="inline text-muted-foreground">Сума: </dt><dd className="inline break-all">{formatUsd((lead.total_usd_full ?? lead.total_usd) as string)} <span className="text-muted-foreground">з розмитненням, орієнтовно</span></dd></div>}
                </dl>
              </Link>
            </li>
          ))}
        </ul>
      )}

      {data && pages > 1 && (
        <nav className="flex items-center justify-center gap-3 mt-6" aria-label="Сторінки">
          <button type="button" disabled={page <= 1} onClick={() => setParams({ page: String(page - 1) })}
            className="min-h-11 px-3 py-1 border border-input rounded-lg disabled:opacity-40">← Назад</button>
          <span className="text-sm text-muted-foreground">{page} / {pages}</span>
          <button type="button" disabled={page >= pages} onClick={() => setParams({ page: String(page + 1) })}
            className="min-h-11 px-3 py-1 border border-input rounded-lg disabled:opacity-40">Далі →</button>
        </nav>
      )}
    </div>
  );
}
