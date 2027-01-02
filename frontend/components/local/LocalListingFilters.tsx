'use client';
import { useRouter, useSearchParams } from 'next/navigation';
import { useCallback, useEffect, useEffectEvent, useId, useRef, useState, useTransition, type FormEvent } from 'react';
import { localApi } from '@/api/local';
import { CityOption, LocalConfig, Region } from '@/lib/types';
import CityAutocomplete from './CityAutocomplete';
import MakeModelSelect, { useMakes, useModels, type MakeModel } from './MakeModelSelect';
import { buildQuery, filterKey, formFromUrl, NO_CAR, SELECT_FILTERS, type FilterForm } from './filter-form';
import ErrorState from '@/components/ui/ErrorState';
import { countActiveFilters, isIncompleteYear, RADIUS_OPTIONS_KM } from '@/lib/local-filters';
import { filterChips } from '@/lib/filter-chips';
import { searchSuggestions, typedMake } from '@/lib/catalog-search';
import Combobox from '@/components/ui/Combobox';
import { ChevronDown, Plus, SlidersHorizontal, X } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Card } from '@/components/shadcn/card';
import { ICON_STROKE } from '@/lib/utils';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from './field-classes';
import { volumeBound } from '@/lib/engine-volume';
import { BODY_LABELS, FUEL_LABELS, TRANSMISSION_LABELS, optionsOf } from '@/lib/labels';
import NumberInput from '@/components/forms/NumberInput';
import { numberError } from '@/lib/number-input';
import { listingsCount } from '@/lib/plural';
import { useHydrated } from '@/lib/use-hydrated';
import { formatIsoDay } from '@/lib/format';

const CURRENCIES = ['UAH', 'USD', 'EUR'] as const;

/** The backend refuses a longer `make_id` list (MAX_MAKE_IDS). */
const MAX_MAKES = 10;

/** A pause after the last keystroke that counts as «typed»: long enough not to search on every letter. */
const TYPING_PAUSE_MS = 800;

/** A choice applies at once, typing after a pause, «blur» only when the field is left (the city box). */
type Edit = { kind: 'now' | 'later' | 'blur' };

/** `ratesDate` — date of the NBU rate the backend used for the price filter (ISO) or null. */
export default function LocalListingFilters({ ratesDate = null, count = null }: { ratesDate?: string | null; count?: number | null }) {
  const router = useRouter();
  const sp = useSearchParams();
  const hydrated = useHydrated();
  const [pending, startTransition] = useTransition();
  const baseId = useId();
  const fid = (k: string) => `${baseId}-${k}`;
  // 10.24: on a narrow screen the filters are collapsed; on ≥768px the block is always visible (md:block).
  const [open, setOpen] = useState(false);
  const activeCount = countActiveFilters((k) => sp.get(k));
  const panelId = `${baseId}-panel`;

  const [regions, setRegions] = useState<Region[]>([]);
  const [regionsError, setRegionsError] = useState<unknown>(null);
  const [config, setConfig] = useState<LocalConfig | null>(null);
  // 8.2: the city is searched within the region; the URL keeps the id.
  const [cityOption, setCityOption] = useState<CityOption | null>(null);

  const [form, setForm] = useState(() => formFromUrl(sp));
  const update = (patch: Partial<FilterForm>) => setForm((prev) => ({ ...prev, ...patch }));
  const {
    car, pickedMakes, yearMin, yearMax, priceMin, priceMax, priceCurrency, fuel, transmission, bodyType,
    region, city, radius, mileageMax, search, engineMin, engineMax, powerMin, powerMax, selects,
  } = form;
  const { makes } = useMakes();
  // An example of the size the chosen currency has: dollars under «UAH» made people type dollars.
  const priceHint = priceCurrency === 'UAH' ? ['напр. 200000', 'напр. 1200000'] : ['напр. 5000', 'напр. 30000'];
  const extraCount = [fuel, transmission, bodyType, mileageMax, engineMin.text, engineMax.text, powerMin, powerMax, ...Object.values(selects)].filter(Boolean).length;
  const moreId = `${baseId}-more`;
  const [moreOpen, setMoreOpen] = useState(
    ['fuel_type', 'transmission', 'body_type', 'mileage_max', 'engine_cc_min', 'engine_cc_max', 'engine_power_min', 'engine_power_max', 'imported_from_usa', ...SELECT_FILTERS.map((s) => s.key)]
      .some((k) => sp.get(k)),
  );

  // 10-Q13: the form follows the URL on back/forward and links. State is adjusted during render (not in an effect)
  // when the query string changes, so the fields never show a stale frame. A query the form has sent itself is
  // skipped: by the time its results arrive the person may have typed on.
  const spKey = sp.toString();
  const [syncedKey, setSyncedKey] = useState(spKey);
  const [sent, setSent] = useState<string[]>([]);
  // The city whose name has to be looked up: one that came with the address, not one picked here.
  const [urlCity, setUrlCity] = useState({ city: sp.get('city'), region: sp.get('region') });
  if (syncedKey !== spKey && sent.includes(spKey)) {
    setSyncedKey(spKey);
    setSent(sent.slice(sent.indexOf(spKey) + 1));
  } else if (syncedKey !== spKey) {
    setSyncedKey(spKey);
    setSent([]);
    setUrlCity({ city: sp.get('city'), region: sp.get('region') });
    setForm(formFromUrl(sp));
    // A city from the URL is resolved by the effect below; no city in the URL clears the picked option.
    if (!sp.get('city')) setCityOption(null);
  }

  const loadRegions = useCallback(() => {
    setRegionsError(null);
    localApi.regions().then(setRegions).catch(setRegionsError);
  }, []);

  useEffect(() => {
    loadRegions();
  }, [loadRegions]);

  useEffect(() => {
    localApi.config().then(setConfig).catch(() => setConfig(null));
  }, []);

  // The ?city=<id> link: the label is taken from the quick list of the region (big cities), otherwise a neutral
  // one.
  useEffect(() => {
    const { city: initialCity, region: initialRegion } = urlCity;
    if (!initialCity || !initialRegion) return;
    let alive = true;
    void localApi.cities(Number(initialRegion))
      .then((rows) => rows.find((c) => String(c.id) === initialCity))
      .catch(() => undefined)
      .then((c) => {
        if (!alive) return;
        // a town outside the short list keeps the name it was picked with
        setCityOption((prev) => prev?.id === Number(initialCity) ? prev : {
          id: Number(initialCity), name: c?.name ?? 'Обраний населений пункт', region: Number(initialRegion),
          region_name: c?.region_name ?? '', district_name: c?.district_name ?? '',
          label: c ? [c.name, c.region_name].filter(Boolean).join(' · ') : 'Обраний населений пункт',
        });
      });
    return () => { alive = false; };
  }, [urlCity]);

  // The newest query asked for, whether or not its results are here yet.
  const latest = sent.at(-1) ?? spKey;
  const unapplied = useRef(false);
  const resultsRef = useRef<HTMLDivElement>(null);

  function navigate(query: string, mode: 'push' | 'replace') {
    setSent([...sent, query]);
    startTransition(() => router[mode](query ? `/ua?${query}` : '/ua', { scroll: false }));
  }

  function commit(mode: 'push' | 'replace') {
    unapplied.current = false;
    const query = buildQuery(form, sp.get('ordering'));
    if (filterKey(query) !== filterKey(latest)) navigate(query, mode);
  }

  /** A half-typed number waits: applying it would only answer «wrong filter». The button and Enter still send it. */
  function autoCommit(mode: 'push' | 'replace') {
    const unfinished = [yearMin, yearMax].some(isIncompleteYear)
      || [priceMin, priceMax].some((v) => numberError(v, { min: 0 }))
      || numberError(mileageMax, { integer: true, min: 0 })
      || [engineMin, engineMax].some(({ text, cc }) => text.trim() && Number.isNaN(cc));
    if (!unfinished) commit(mode);
  }

  const [edit, setEdit] = useState<Edit | null>(null);
  function touch(kind: Edit['kind']) {
    unapplied.current = true;
    setEdit({ kind });
  }

  // Runs after the render that holds the new value of the field, so the query is built from it.
  const onEdit = useEffectEvent(autoCommit);
  useEffect(() => {
    if (!edit || edit.kind === 'blur') return;
    const now = edit.kind === 'now';
    const timer = window.setTimeout(() => onEdit(now ? 'push' : 'replace'), now ? 0 : TYPING_PAUSE_MS);
    return () => window.clearTimeout(timer);
  }, [edit]);

  /** Only what the person changes in a field bubbles here, not what the form fills in by itself. */
  function onFieldChange(e: FormEvent<HTMLFormElement>) {
    const field = e.target as HTMLElement;
    // the fields with suggestions decide for themselves when their text counts (the city box: only a picked option)
    if (field.getAttribute('role') !== 'combobox') touch(field instanceof HTMLSelectElement ? 'now' : 'later');
  }

  /** The phone panel covers the results: closing it shows them. */
  function showResults() {
    if (!open) return;
    setOpen(false);
    (document.activeElement as HTMLElement | null)?.blur();
    // after the panel is gone from the page
    requestAnimationFrame(() => resultsRef.current?.scrollIntoView({ block: 'start' }));
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    setEdit(null);
    commit('push');
    showResults();
  }

  function reset() {
    setForm(formFromUrl(new URLSearchParams()));
    setCityOption(null);
    setEdit(null);
    unapplied.current = false;
    if (latest) navigate('', 'push');
    showResults();
  }

  function removeFilter(without: string) {
    const next = new URLSearchParams(without);
    setForm(formFromUrl(next));
    if (!next.get('city')) setCityOption(null);
    setEdit(null);
    unapplied.current = false;
    navigate(without, 'push');
  }

  /** A recognised or emptied make applies at once; a half-typed one waits until the field is left. */
  function onCarTyped(value: MakeModel, field: 'make' | 'model') {
    const text = field === 'make' ? value.make : value.model;
    const id = field === 'make' ? value.makeId : value.modelId;
    touch(!text || id ? 'now' : 'blur');
  }

  /** A name typed before its list arrived is recognised only now; the edit that waited for it applies at once. */
  function onCarChange(value: MakeModel) {
    update({ car: value });
    const recognised = (value.makeId && !car.makeId) || (value.modelId && !car.modelId);
    if (recognised && unapplied.current) touch('now');
  }

  function addMake() {
    update({ pickedMakes: [...new Set([...pickedMakes, car.makeId])], car: NO_CAR });
    touch('now');
  }

  const makeName = (id: string) => makes?.find((m) => String(m.id) === id)?.name ?? `Марка №${id}`;
  const canAddMake = car.makeId !== '' && pickedMakes.length < MAX_MAKES - 1;

  const searchMake = typedMake(makes ?? [], search)?.make;
  const searchModels = useModels(searchMake ? String(searchMake.id) : '');
  const suggestions = searchSuggestions(makes ?? [], searchModels, search);

  const latestParams = new URLSearchParams(latest);
  const chips = filterChips(latest, {
    make: makeName,
    // the field has the name of the applied model once the list of models is loaded
    model: car.modelId === latestParams.get('model_id') ? car.model : '',
    region: (id) => regions.find((r) => String(r.id) === id)?.name ?? 'Область',
    city: cityOption?.name ?? 'Населений пункт',
  });

  const inputCls = FIELD_CLASS;
  const labelCls = FIELD_LABEL_CLASS;

  return (
    // the page dims the results while `data-pending` is here
    <>
    <Card className="gap-0 p-4" data-pending={pending || undefined}>
      <p role="status" className="sr-only">{pending || count === null ? '' : `Знайдено ${listingsCount(count)}`}</p>
      <button
        type="button"
        className="md:hidden w-full min-h-11 flex items-center justify-between gap-2 rounded-md text-sm font-medium text-foreground"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="inline-flex items-center gap-2">
          <SlidersHorizontal className="size-5 text-link" strokeWidth={ICON_STROKE} aria-hidden="true" />
          <span>Фільтри{activeCount > 0 ? ` (${activeCount})` : ''}</span>
        </span>
        <ChevronDown className={`size-5 text-muted-foreground transition-transform ${open ? 'rotate-180' : ''}`} strokeWidth={ICON_STROKE} aria-hidden="true" />
      </button>
      <form
        id={panelId}
        action="/ua"
        noValidate
        onChange={onFieldChange}
        onSubmit={onSubmit}
        onBlur={() => { if (unapplied.current) autoCommit('push'); }}
        className={`${open ? 'block' : 'hidden'} md:block space-y-4 mt-4 md:mt-0`}
      >
      {/* what has no field of its own, so that a form sent without JavaScript keeps it */}
      {city && <input type="hidden" name="city" value={city} />}
      {pickedMakes.length > 0 && <input type="hidden" name="make_id" value={pickedMakes.join(',')} />}
      {sp.get('ordering') && <input type="hidden" name="ordering" value={sp.get('ordering') ?? ''} />}
      {regionsError ? <ErrorState error={regionsError} onRetry={loadRegions} /> : null}
      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-x-3 gap-y-4">
        <div className="col-span-2 md:col-span-1 lg:col-span-2">
          <Combobox
            id={fid('f1')}
            label="Пошук"
            name="search"
            placeholder="Марка, модель..."
            value={search}
            options={suggestions.map((name) => ({ key: name, label: name }))}
            onType={(text) => { update({ search: text }); touch(text ? 'later' : 'now'); }}
            onPick={(option) => { update({ search: option.label }); touch('now'); }}
          />
        </div>
        <MakeModelSelect value={car} onChange={onCarChange} onTyped={onCarTyped} makes={makes} labelClassName={labelCls} modelDisabled={pickedMakes.length > 0} names={{ make: 'make', model: 'model' }} />
        <div>
          <label htmlFor={fid('f11')} className={labelCls}>Область</label>
          <select id={fid('f11')} name="region" className={inputCls} value={region} onChange={e => { update({ region: e.target.value, city: '' }); setCityOption(null); }}>
            <option value="">Вся Україна</option>
            {regions.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </div>
        <div className="col-span-2 md:col-span-1">
          <CityAutocomplete
            id={fid('f12')}
            label="Населений пункт"
            labelClassName={labelCls}
            inputClassName={inputCls}
            placeholder="Усі населені пункти"
            hint="Почніть вводити: Київ, Бровари…"
            value={cityOption}
            regionId={region ? Number(region) : undefined}
            minChars={config?.city_search_min_chars ?? 2}
            limit={config?.city_search_limit ?? 20}
            onChange={(opt) => {
              touch(opt ? 'now' : 'blur');
              setCityOption(opt);
              update(opt ? { city: String(opt.id), region: String(opt.region) } : { city: '' });
            }}
            onClear={() => touch('now')}
          />
        </div>
        {city && (
          <div className="col-span-2 md:col-span-1">
            <label htmlFor={fid('radius')} className={labelCls}>Радіус пошуку</label>
            <select id={fid('radius')} name="radius_km" className={inputCls} value={radius} onChange={e => update({ radius: e.target.value })}>
              <option value="">Тільки це місто</option>
              {RADIUS_OPTIONS_KM.map(km => <option key={km} value={km}>+ {km} км</option>)}
            </select>
            {radius && (
              // CC BY 4.0 asks to name the source of the coordinates
              <p className="mt-1 text-xs text-muted-foreground">
                Відстань між містами, координати: <a href="https://www.geonames.org/" target="_blank" rel="noopener noreferrer" className="underline">GeoNames</a>, <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer" className="underline">CC BY 4.0</a>
              </p>
            )}
          </div>
        )}
        <div>
          <label htmlFor={fid('f5')} className={labelCls}>Рік від</label>
          <Input id={fid('f5')} name="year_min" inputMode="numeric" maxLength={4} placeholder="від" value={yearMin} onChange={e => update({ yearMin: e.target.value.replace(/\D/g, '') })} />
        </div>
        <div>
          <label htmlFor={fid('f6')} className={labelCls}>Рік до</label>
          <Input id={fid('f6')} name="year_max" inputMode="numeric" maxLength={4} placeholder="до" value={yearMax} onChange={e => update({ yearMax: e.target.value.replace(/\D/g, '') })} />
        </div>
        <div>
          <label htmlFor={fid('f7')} className={labelCls}>Ціна від</label>
          <NumberInput id={fid('f7')} name="price_min" min={0} placeholder={priceHint[0]} value={priceMin} onValueChange={(value) => update({ priceMin: value })} />
        </div>
        <div>
          <label htmlFor={fid('f8')} className={labelCls}>Ціна до</label>
          <NumberInput id={fid('f8')} name="price_max" min={0} placeholder={priceHint[1]} value={priceMax} onValueChange={(value) => update({ priceMax: value })} />
        </div>
        <div>
          <label htmlFor={fid('f7c')} className={labelCls}>Валюта ціни</label>
          <select id={fid('f7c')} name="price_currency" className={inputCls} value={priceCurrency} onChange={e => update({ priceCurrency: e.target.value })}>
            {CURRENCIES.map(c => <option key={c} value={c}>{c}</option>)}
          </select>
          {ratesDate && (sp.get('price_min') || sp.get('price_max')) && (
            <p className="mt-1 text-xs text-muted-foreground" data-testid="ua-rates-date">
              за курсом НБУ на {formatIsoDay(ratesDate)}
            </p>
          )}
        </div>
      </div>
      {canAddMake && (
        <Button type="button" variant="ghost" className="text-link" onClick={addMake}>
          <Plus strokeWidth={ICON_STROKE} aria-hidden="true" />
          Ще одна марка
        </Button>
      )}
      {pickedMakes.length > 0 && car.make && !car.makeId && (
        <p className="text-xs text-muted-foreground">Марку, якої немає у списку, не буде враховано.</p>
      )}
      <div>
        <button
          type="button"
          className="inline-flex min-h-11 items-center gap-1.5 rounded-md text-sm font-medium text-link hover:text-link/80"
          aria-expanded={moreOpen}
          aria-controls={moreId}
          onClick={() => setMoreOpen((v) => !v)}
        >
          <span>Більше фільтрів{extraCount > 0 ? ` (${extraCount})` : ''}</span>
          <ChevronDown className={`size-4 transition-transform ${moreOpen ? 'rotate-180' : ''}`} strokeWidth={ICON_STROKE} aria-hidden="true" />
        </button>
      </div>
      <div id={moreId} className={`${moreOpen ? 'grid' : 'hidden'} grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-x-3 gap-y-4`}>
        <div>
          <label htmlFor={fid('f4')} className={labelCls}>Тип палива</label>
          <select id={fid('f4')} name="fuel_type" className={inputCls} value={fuel} onChange={e => update({ fuel: e.target.value })}>
            <option value="">Всі</option>
            {optionsOf(FUEL_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('f9')} className={labelCls}>КПП</label>
          <select id={fid('f9')} name="transmission" className={inputCls} value={transmission} onChange={e => update({ transmission: e.target.value })}>
            <option value="">Всі</option>
            {optionsOf(TRANSMISSION_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('f10')} className={labelCls}>Тип кузова</label>
          <select id={fid('f10')} name="body_type" className={inputCls} value={bodyType} onChange={e => update({ bodyType: e.target.value })}>
            <option value="">Всі</option>
            {optionsOf(BODY_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('f13')} className={labelCls}>Пробіг до, км</label>
          <NumberInput id={fid('f13')} name="mileage_max" integer min={0} placeholder="напр. 200000" value={mileageMax} onValueChange={(value) => update({ mileageMax: value })} />
        </div>
        <div>
          <label htmlFor={fid('engine-min')} className={labelCls}>Двигун від, л</label>
          <Input id={fid('engine-min')} inputMode="decimal" placeholder="напр. 1,6" value={engineMin.text} onChange={e => update({ engineMin: volumeBound(e.target.value, 'min') })} />
        </div>
        <div>
          <label htmlFor={fid('engine-max')} className={labelCls}>Двигун до, л</label>
          <Input id={fid('engine-max')} inputMode="decimal" placeholder="напр. 3,0" value={engineMax.text} onChange={e => update({ engineMax: volumeBound(e.target.value, 'max') })} />
        </div>
        <div>
          <label htmlFor={fid('power-min')} className={labelCls}>Потужність від, к.с.</label>
          <Input id={fid('power-min')} name="engine_power_min" type="number" min={0} placeholder="напр. 100" value={powerMin} onChange={e => update({ powerMin: e.target.value })} />
        </div>
        <div>
          <label htmlFor={fid('power-max')} className={labelCls}>Потужність до, к.с.</label>
          <Input id={fid('power-max')} name="engine_power_max" type="number" min={0} placeholder="напр. 200" value={powerMax} onChange={e => update({ powerMax: e.target.value })} />
        </div>
        {SELECT_FILTERS.map(({ key, label, options }) => (
          <div key={key}>
            <label htmlFor={fid(key)} className={labelCls}>{label}</label>
            <select id={fid(key)} name={key} className={inputCls} value={selects[key]} onChange={e => update({ selects: { ...selects, [key]: e.target.value } })}>
              <option value="">Всі</option>
              {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </div>
        ))}
      </div>
      {/* on a phone a bar at the bottom of the screen while the panel is open; it makes room for a list of suggestions */}
      <div
        data-mobile-bar={open || undefined}
        className={`flex flex-wrap gap-3 border-t pt-4 max-md:fixed max-md:inset-x-0 max-md:bottom-[var(--cookie-banner-h,0px)] max-md:z-40 max-md:bg-card max-md:px-3 max-md:pt-2 max-md:pb-[max(0.5rem,env(safe-area-inset-bottom))] max-md:[form:has([role=listbox])_&]:hidden ${hydrated && activeCount === 0 ? 'md:hidden' : ''}`}
      >
        {open && count === 0 && !pending && (
          <p className="w-full text-sm text-foreground md:hidden">Нічого не знайдено: змініть фільтри</p>
        )}
        {/* with JavaScript the filters apply by themselves: the button only closes the panel of a phone */}
        <Button type="submit" className={`px-6 font-medium max-md:flex-1 ${hydrated ? 'md:hidden' : ''}`}>
          {!hydrated ? 'Застосувати' : pending || count === null ? 'Показати оголошення' : `Показати ${listingsCount(count)}`}
        </Button>
        {activeCount > 0 && (
          <Button type="button" variant="outline" aria-label="Скинути фільтри" onClick={reset}>
            <span className="md:hidden">Скинути</span>
            <span className="max-md:hidden">Скинути фільтри</span>
          </Button>
        )}
      </div>
      </form>
    </Card>
    {/* what is applied, outside the panel: visible while it is closed; also where «Показати» scrolls to */}
    <div ref={resultsRef} className="scroll-mt-20">
      {chips.length > 0 && (
        <ul aria-label="Обрані фільтри" className="mt-3 flex flex-wrap gap-2">
          {chips.map((chip) => (
            <li key={chip.id} className="max-w-full">
              <Button type="button" variant="outline" className="max-w-full" aria-label={chip.label} onClick={() => removeFilter(chip.without)}>
                <span className="truncate">{chip.text}</span>
                <X strokeWidth={ICON_STROKE} aria-hidden="true" />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
    </>
  );
}
