'use client';
/**
 * Autocomplete of a locality (task 8.2, A3.2): combobox + listbox per ARIA.
 *
 * - a request only from `minChars` characters (limits from /local/config/), debounce, stale requests are
 * cancelled;
 * - the list itself (keys, touch, «×») is components/ui/Combobox;
 * - with a region chosen and nothing typed, its big cities are offered at once;
 * - «Пошук…», «Нічого не знайдено», network error — as visible text;
 * - changing the text after a selection resets the selection (onChange(null)): the form will not submit
 * «text without a locality».
 */
import { useEffect, useRef, useState } from 'react';
import { localApi } from '@/api/local';
import type { CityOption } from '@/lib/types';
import Combobox from '@/components/ui/Combobox';

export type { CityOption };

const DEBOUNCE_MS = 250;

interface Props {
  id: string;
  label: string;
  value: CityOption | null;
  onChange: (city: CityOption | null) => void;
  regionId?: number;
  minChars: number;
  limit: number;
  error?: string;
  disabled?: boolean;
  required?: boolean;
  placeholder?: string;
  inputClassName?: string;
  labelClassName?: string;
  /** A visible line under the field. */
  hint?: string;
  onClear?: () => void;
  /** Where to search; the catalog's address is closed together with C2C. */
  search?: typeof localApi.searchCities;
}

export default function CityAutocomplete({
  id, label, value, onChange, regionId, minChars, limit, error, disabled, required,
  placeholder = 'Почніть вводити назву', inputClassName, labelClassName, hint, onClear,
  search = localApi.searchCities,
}: Props) {
  const [query, setQuery] = useState(value?.label ?? '');
  const [options, setOptions] = useState<CityOption[]>([]);
  const [quick, setQuick] = useState<{ region: number; rows: CityOption[] }>({ region: 0, rows: [] });
  const [isLoading, setIsLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  // An external value (editing, form reset) is shown in the field.
  const valueLabel = value?.label ?? null;
  const [shownValue, setShownValue] = useState(valueLabel);
  if (valueLabel !== shownValue) {
    setShownValue(valueLabel);
    if (valueLabel !== null) setQuery(valueLabel);
    else if (query === shownValue) setQuery(''); // the city was cleared from outside, nothing typed over it
  }

  const term = query.trim();
  const typing = !value || query !== value.label;
  const active = typing && term.length >= minChars;

  useEffect(() => {
    if (!active) return;
    const timer = window.setTimeout(() => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setIsLoading(true);
      setFetchError(null);
      search({ q: term, region: regionId, limit }, controller.signal)
        .then((rows) => {
          if (controller.signal.aborted) return;
          setOptions(rows);
          setSearched(true);
        })
        .catch(() => {
          if (controller.signal.aborted) return;
          setOptions([]);
          setFetchError('Не вдалося завантажити населені пункти. Спробуйте ще раз.');
          setSearched(true);
        })
        .finally(() => { if (!controller.signal.aborted) setIsLoading(false); });
    }, DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [active, term, regionId, limit, search]);

  useEffect(() => () => { abortRef.current?.abort(); }, []);

  useEffect(() => {
    if (!regionId) return;
    let alive = true;
    localApi.cities(regionId)
      .then((cities) => {
        if (!alive) return;
        setQuick({
          region: regionId,
          rows: cities.map((c) => ({
            id: c.id, name: c.name, region: regionId, region_name: c.region_name,
            district_name: c.district_name ?? '', label: c.name,
          })),
        });
      })
      // without the quick list the search by typing still works
      .catch(() => undefined);
    return () => { alive = false; };
  }, [regionId]);

  const handleType = (text: string) => {
    setQuery(text);
    setSearched(false);
    setOptions([]);
    if (value !== null) onChange(null);
  };

  const pick = (option: CityOption) => {
    abortRef.current?.abort();
    setQuery(option.label);
    onChange(option);
  };

  const quickShown = !term && quick.region === regionId ? quick.rows : [];
  const found = active && !isLoading && !fetchError ? options : quickShown;
  const status = !active ? null
    : isLoading ? <li className="px-3 py-2 text-sm text-muted-foreground">Пошук…</li>
    : fetchError ? <li role="alert" className="px-3 py-2 text-sm text-destructive">{fetchError}</li>
    : searched && options.length === 0
      ? <li className="px-3 py-2 text-sm text-muted-foreground">Нічого не знайдено. Перевірте написання.</li>
      : null;

  return (
    <Combobox
      id={id}
      label={label}
      value={query}
      onType={handleType}
      options={found.map((city) => ({ key: city.id, label: city.label, city }))}
      onPick={(option) => pick(option.city)}
      onClear={() => { handleType(''); onClear?.(); }}
      status={status}
      autoHighlight={active}
      hint={hint}
      error={error}
      disabled={disabled}
      aria-required={required || undefined}
      placeholder={placeholder}
      inputClassName={inputClassName}
      labelClassName={labelClassName}
    />
  );
}
