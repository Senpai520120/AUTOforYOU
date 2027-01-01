'use client';
import { useEffect, useRef, useState } from 'react';
import { useRequireAuth } from '@/lib/use-require-auth';
import Link from 'next/link';
import { getSavedSearches, deleteSavedSearch, patchSavedSearch } from '@/api/saved-searches';
import LoadingState from '@/components/ui/LoadingState';
import ErrorState from '@/components/ui/ErrorState';
import EmptyState from '@/components/ui/EmptyState';
import LoadMore from '@/components/ui/LoadMore';
import { getErrorMessage } from '@/lib/errors';
import { usePaginatedList } from '@/lib/usePaginatedList';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import type { CatalogItem, Region, SavedSearch, SavedSearchFrequency } from '@/lib/types';
import { localApi } from '@/api/local';
import { useMakes } from '@/components/local/MakeModelSelect';
import { Search } from 'lucide-react';
import { formatDate, formatNumber, CURRENCY_SIGNS } from '@/lib/format';
import { volumeOfCc } from '@/lib/engine-volume';
import {
  accidentLabel, BODY_LABELS, COLOR_LABELS, customsLabel, DRIVE_LABELS, FUEL_LABELS, IMPORT_FUEL_LABELS,
  IMPORT_ORIGIN_FROM, type ImportOrigin, taxiLabel, TRANSMISSION_LABELS,
} from '@/lib/labels';
import { useSiteConfig } from '@/lib/use-site-config';
import CabinetBackLink from '@/components/ui/CabinetBackLink';

const KINDS = {
  local: { label: 'Оголошення по Україні', path: '/ua', fallback: 'Всі оголошення', news: 'нові авто' },
  lot: { label: 'Лоти з аукціонів', path: '/listings', fallback: 'Всі лоти', news: 'нові лоти' },
} as const;

const SELLER_LABELS: Record<string, string> = { private: 'приватна особа', dealer: 'перевірений дилер' };

/** `model_name` is what the server names behind `model_id`, like `city_name`. */
type ShownSearch = SavedSearch & { model_name?: string };

function filtersLabel(
  { kind, filters, city_name: cityName, model_name: modelName }: ShownSearch, makes: CatalogItem[], regions: Region[],
) {
  const parts: string[] = [];
  if (filters.make) parts.push(filters.make);
  // ids are kept when several makes are saved (and for one saved through the API)
  for (const id of kind === 'local' && filters.make_id ? filters.make_id.split(',') : []) {
    const make = makes.find((m) => String(m.id) === id);
    if (make) parts.push(make.name);
  }
  if (filters.model) parts.push(filters.model);
  if (modelName) parts.push(modelName);
  if (cityName) parts.push(filters.radius_km ? `${cityName} + ${filters.radius_km} км` : cityName);
  // the city says more than its region
  const region = !filters.city && regions.find((r) => String(r.id) === filters.region);
  if (region) parts.push(region.name);
  if (filters.year_min || filters.year_max) {
    parts.push(`${filters.year_min ?? ''}–${filters.year_max ?? ''} р.`);
  }
  if (filters.price_min || filters.price_max) {
    // Bare price is in UAH (4.4); price_currency picks another one.
    parts.push(`${filters.price_min ?? ''}–${filters.price_max ?? ''} ${CURRENCY_SIGNS[filters.price_currency] ?? 'грн'}`);
  }
  // Lot params differ from the ones of private ads.
  if (filters.min_price || filters.max_price) {
    const [from, to] = [filters.min_price, filters.max_price].map((price) => (price ? formatNumber(Number(price)) : ''));  // the API answers «20000.00»
    parts.push(`${from}–${to} ${CURRENCY_SIGNS[filters.currency] ?? ''}`.trim());
  }
  const fuels = kind === 'lot' ? IMPORT_FUEL_LABELS : FUEL_LABELS;
  if (filters.fuel_type) parts.push(fuels[filters.fuel_type] ?? filters.fuel_type);
  if (filters.transmission) parts.push(TRANSMISSION_LABELS[filters.transmission]);
  if (filters.body_type) parts.push(BODY_LABELS[filters.body_type]);
  if (filters.drive_type) parts.push(`привід: ${DRIVE_LABELS[filters.drive_type].toLowerCase()}`);
  if (filters.color) parts.push(`колір: ${COLOR_LABELS[filters.color].toLowerCase()}`);
  if (filters.mileage_max) parts.push(`пробіг до ${formatNumber(Number(filters.mileage_max))} км`);
  if (filters.customs_cleared) parts.push(customsLabel(filters.customs_cleared === 'true').toLowerCase());
  if (filters.accident) parts.push(accidentLabel(filters.accident === 'true'));
  if (filters.engine_cc_min || filters.engine_cc_max) {
    parts.push(`${volumeOfCc(filters.engine_cc_min).text}–${volumeOfCc(filters.engine_cc_max).text} л`);
  }
  const origin = filters.import_origin || (filters.imported_from_usa === 'true' ? 'usa' : '');
  if (origin) parts.push(IMPORT_ORIGIN_FROM[origin as ImportOrigin].replace(/^З/, 'пригнано з'));
  if (filters.doors) parts.push(`дверей: ${filters.doors}`);
  if (filters.engine_power_min || filters.engine_power_max) {
    parts.push(`${filters.engine_power_min ?? ''}–${filters.engine_power_max ?? ''} к.с.`);
  }
  if (filters.was_taxi) parts.push(taxiLabel(filters.was_taxi === 'true').toLowerCase());
  if (filters.exchange) parts.push(filters.exchange === 'true' ? 'з обміном' : 'без обміну');
  if (filters.seller_type) parts.push(SELLER_LABELS[filters.seller_type]);
  if (filters.with_photos) parts.push('з фото');
  if (filters.source_auction) parts.push(filters.source_auction.toUpperCase());
  if (filters.damage) parts.push(`пошкодження: ${filters.damage}`);
  if (filters.search) parts.push(`«${filters.search}»`);
  return parts.join(', ') || KINDS[kind].fallback;
}

export default function SavedSearchesPage() {
  const { user, loading } = useRequireAuth();
  const list = usePaginatedList<SavedSearch>(getSavedSearches);
  const lotsEnabled = useSiteConfig()?.lots_enabled === true;
  const { makes } = useMakes();
  const [regions, setRegions] = useState<Region[]>([]);
  const { items, setItems, hasNext, busy, error, load } = list;
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [toDelete, setToDelete] = useState<SavedSearch | null>(null);

  useEffect(() => {
    if (user) load();
  }, [user, load]);

  // Without the list the description only lacks the region.
  const needsRegions = items.some((s) => s.filters.region && !s.filters.city);
  useEffect(() => {
    if (needsRegions) localApi.regions().then(setRegions).catch(() => undefined);
  }, [needsRegions]);

  const confirmRemove = async () => {
    if (!toDelete) return;
    const target = toDelete;
    setActionError(null);
    try {
      await deleteSavedSearch(target.id);
      setItems(prev => prev.filter(s => s.id !== target.id));
      headingRef.current?.focus({ preventScroll: true }); // the pressed button is gone with its row
    } catch (e) {
      setActionError(getErrorMessage(e));
    } finally {
      setToDelete(null);
    }
  };

  const changeAlerts = (item: SavedSearch, value: string) =>
    save(item, value === 'off' ? { notify: false } : { notify: true, frequency: value as SavedSearchFrequency });

  const save = async (item: SavedSearch, change: Parameters<typeof patchSavedSearch>[1]) => {
    setActionError(null);
    try {
      await patchSavedSearch(item.id, change);
      setItems(prev => prev.map(s => s.id === item.id ? { ...s, ...change } : s));
    } catch (e) {
      setActionError(getErrorMessage(e));
    }
  };

  if (loading || !user) return <LoadingState />;

  return (
    <div className="max-w-2xl mx-auto">
      <CabinetBackLink />
      <h1 ref={headingRef} tabIndex={-1} className="text-2xl font-medium text-foreground mb-4 focus:outline-none">Збережені пошуки</h1>

      {actionError && <p role="alert" className="mb-4 text-sm text-destructive bg-destructive/10 border border-destructive/40 rounded-lg px-3 py-2">{actionError}</p>}

      {busy ? (
        <LoadingState />
      ) : error ? (
        <ErrorState error={error} onRetry={load} />
      ) : items.length === 0 && !hasNext ? (
        <EmptyState icon={<Search className="size-6" strokeWidth={1.5} />} title="Немає збережених пошуків" action={{ label: 'Перейти до каталогу', href: lotsEnabled ? '/listings' : '/ua' }} />
      ) : (
        <ul className="space-y-3">
          {items.map(item => (
            <li key={item.id} className="bg-card border border-border rounded-xl p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="flex-1 min-w-0">
                  <div className="font-medium text-foreground text-sm">{item.name}</div>
                  {!item.notify && <div className="text-xs font-medium text-foreground mt-0.5">Призупинено</div>}
                  <div className="text-xs text-muted-foreground mt-0.5">{KINDS[item.kind].label}</div>
                  <div className="text-xs text-muted-foreground mt-0.5 break-words">{filtersLabel(item, makes ?? [], regions)}</div>
                  {item.last_notified_at && (
                    <div className="text-xs text-muted-foreground mt-0.5">
                      Останнє сповіщення: {formatDate(item.last_notified_at)}
                    </div>
                  )}
                </div>
                <div className="flex items-center gap-3 flex-shrink-0">
                  {!item.notify && (
                    <button
                      onClick={() => void save(item, { notify: true })}
                      className="text-xs text-link hover:underline"
                    >
                      Відновити
                    </button>
                  )}
                  <button
                    onClick={() => setToDelete(item)}
                    className="text-xs text-muted-foreground hover:text-destructive transition-colors"
                  >
                    Видалити
                  </button>
                </div>
              </div>
              <label className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                Повідомляти
                <select
                  value={item.notify ? item.frequency : 'off'}
                  onChange={(e) => void changeAlerts(item, e.target.value)}
                  className="rounded-lg border border-input bg-card px-2 py-1 text-base md:text-sm text-foreground"
                >
                  <option value="instant">Одразу</option>
                  <option value="daily">Раз на день</option>
                  <option value="off">Не повідомляти</option>
                </select>
              </label>
              <label className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
                <input
                  type="checkbox"
                  checked={item.email}
                  onChange={(e) => void save(item, { email: e.target.checked })}
                />
                Надсилати також на пошту
              </label>
              {item.email && !user.is_email_verified && (
                <p className="mt-1 text-xs text-muted-foreground">
                  {user.email ? 'Листи надходитимуть після підтвердження пошти.' : (
                    <>Листи надходитимуть, коли ви <Link href="/me/security" className="text-link underline">додасте email</Link>.</>
                  )}
                </p>
              )}
              <div className="mt-2">
                <Link
                  href={`${KINDS[item.kind].path}?${new URLSearchParams(item.filters).toString()}`}
                  className="text-xs text-link hover:underline"
                >
                  Відкрити пошук →
                </Link>
              </div>
            </li>
          ))}
        </ul>
      )}
      {!busy && !error && <LoadMore list={list} />}
      <ConfirmDialog
        open={toDelete !== null}
        title="Видалити збережений пошук?"
        message={toDelete ? `«${toDelete.name}». Сповіщення про ${KINDS[toDelete.kind].news} за цим пошуком більше не надходитимуть.` : undefined}
        confirmLabel="Видалити пошук"
        onConfirm={confirmRemove}
        onCancel={() => setToDelete(null)}
      />
    </div>
  );
}
