'use client';
import { useRouter, useSearchParams } from 'next/navigation';
import { useCallback, useEffect, useEffectEvent, useId, useRef, useState, useTransition, type FormEvent } from 'react';
import { localApi } from '@/api/local';
import { CityOption, LocalConfig, Region } from '@/lib/types';
import CityAutocomplete from './CityAutocomplete';
import MakeModelSelect, { useMakes, useModels, type MakeModel } from './MakeModelSelect';
import ErrorState from '@/components/ui/ErrorState';
import { countActiveFilters, RADIUS_OPTIONS_KM } from '@/lib/local-filters';
import { ChevronDown, Plus, SlidersHorizontal, X } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Card } from '@/components/shadcn/card';
import { ICON_STROKE } from '@/lib/utils';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from './field-classes';
import { volumeBound, volumeOfCc } from '@/lib/engine-volume';
import { DOOR_COUNTS, DOORS_LABEL, IMPORT_ORIGIN_FROM, BODY_LABELS, COLOR_LABELS, DRIVE_LABELS, FUEL_LABELS, TRANSMISSION_LABELS, optionsOf } from '@/lib/labels';
import NumberInput from '@/components/forms/NumberInput';
import { numberError } from '@/lib/number-input';
import { listingsCount } from '@/lib/plural';
import { useHydrated } from '@/lib/use-hydrated';

const CURRENCIES = ['UAH', 'USD', 'EUR'] as const;

/** The backend refuses a longer `make_id` list (MAX_MAKE_IDS). */
const MAX_MAKES = 10;

/** A pause after the last keystroke that counts as «typed»: long enough not to search on every letter. */
const TYPING_PAUSE_MS = 800;

/** A choice applies at once, typing after a pause, «blur» only when the field is left (the city box). */
type Edit = { kind: 'now' | 'later' | 'blur' };

/** The same filters in another order or on another page are not a new search. */
function filterKey(query: string): string {
  const p = new URLSearchParams(query);
  p.delete('page');
  p.sort();
  return p.toString();
}

/** 8.3: the selects of «more filters» that go to the URL as they are. */
const SELECT_FILTERS = [
  { key: 'drive_type', label: 'Привід', options: optionsOf(DRIVE_LABELS) },
  { key: 'color', label: 'Колір', options: optionsOf(COLOR_LABELS) },
  { key: 'customs_cleared', label: 'Розмитнення', options: [{ value: 'true', label: 'Розмитнені' }, { value: 'false', label: 'Не розмитнені' }] },
  { key: 'accident', label: 'ДТП', options: [{ value: 'false', label: 'Без ДТП' }, { value: 'true', label: 'Після ДТП' }] },
  { key: 'import_origin', label: 'Звідки пригнано', options: optionsOf(IMPORT_ORIGIN_FROM) },
  { key: 'doors', label: DOORS_LABEL, options: DOOR_COUNTS.map((n) => ({ value: String(n), label: String(n) })) },
  { key: 'was_taxi', label: 'Таксі', options: [{ value: 'false', label: 'Не був у таксі' }] },
  { key: 'exchange', label: 'Обмін', options: [{ value: 'true', label: 'Можливий обмін' }] },
  { key: 'seller_type', label: 'Продавець', options: [{ value: 'private', label: 'Приватна особа' }, { value: 'dealer', label: 'Перевірений дилер' }] },
  { key: 'with_photos', label: 'Фото', options: [{ value: 'true', label: 'Лише з фото' }] },
] as const;

function selectsFromUrl(sp: { get: (key: string) => string | null }): Record<string, string> {
  const selects = Object.fromEntries(SELECT_FILTERS.map(({ key }) => [key, sp.get(key) ?? '']));
  // links and saved searches made before 9.65
  if (!selects.import_origin && sp.get('imported_from_usa') === 'true') selects.import_origin = 'usa';
  return selects;
}

/** ISO date (2026-12-12) → 12.12.2026 without a Date object, so the time zone cannot shift the day. */
function formatIsoDate(iso: string): string {
  const [y, m, d] = iso.split('-');
  return y && m && d ? `${d}.${m}.${y}` : iso;
}

function makeIdsFromUrl(sp: { get: (key: string) => string | null }): string[] {
  return (sp.get('make_id') ?? '').split(',').filter(Boolean);
}

/** A single make fills the field; several are shown as picked makes above an empty field. */
function makeModelFromUrl(sp: { get: (key: string) => string | null }): MakeModel {
  const ids = makeIdsFromUrl(sp);
  return {
    make: sp.get('make') ?? '', makeId: ids.length === 1 ? ids[0] : '',
    model: sp.get('model') ?? '', modelId: sp.get('model_id') ?? '',
  };
}

function pickedMakesFromUrl(sp: { get: (key: string) => string | null }): string[] {
  const ids = makeIdsFromUrl(sp);
  return ids.length > 1 ? ids : [];
}

/** `ratesDate` — date of the NBU rate the backend used for the price filter (ISO) or null. */
export default function LocalListingFilters({ ratesDate = null, count = null }: { ratesDate?: string | null; count?: number | null }) {
  const router = useRouter();
  const sp = useSearchParams();
  const hydrated = useHydrated();
  const [pending, startTransition] = useTransition();
  const baseId = useId();
  const fid = (k: string) => `${baseId}-${k}`;
  // 10.24: на вузькому екрані фільтри згорнуті; на ≥768px блок завжди видно (md:block).
  const [open, setOpen] = useState(false);
  const activeCount = countActiveFilters((k) => sp.get(k));
  const panelId = `${baseId}-panel`;

  const [regions, setRegions] = useState<Region[]>([]);
  const [regionsError, setRegionsError] = useState<unknown>(null);
  const [config, setConfig] = useState<LocalConfig | null>(null);
  // 8.2: місто — пошуком у межах області; у URL лишається id.
  const [cityOption, setCityOption] = useState<CityOption | null>(null);

  const [car, setCar] = useState(() => makeModelFromUrl(sp));
  const { makes } = useMakes();
  const [pickedMakes, setPickedMakes] = useState(() => pickedMakesFromUrl(sp));
  const [yearMin, setYearMin] = useState(sp.get('year_min') ?? '');
  const [yearMax, setYearMax] = useState(sp.get('year_max') ?? '');
  const [priceMin, setPriceMin] = useState(sp.get('price_min') ?? '');
  const [priceMax, setPriceMax] = useState(sp.get('price_max') ?? '');
  const [fuel, setFuel] = useState(sp.get('fuel_type') ?? '');
  const [transmission, setTransmission] = useState(sp.get('transmission') ?? '');
  const [bodyType, setBodyType] = useState(sp.get('body_type') ?? '');
  const [region, setRegion] = useState(sp.get('region') ?? '');
  const [city, setCity] = useState(sp.get('city') ?? '');
  const [radius, setRadius] = useState(sp.get('radius_km') ?? '');
  const [mileageMax, setMileageMax] = useState(sp.get('mileage_max') ?? '');
  const [search, setSearch] = useState(sp.get('search') ?? '');
  const [engineMin, setEngineMin] = useState(() => volumeOfCc(sp.get('engine_cc_min')));
  const [engineMax, setEngineMax] = useState(() => volumeOfCc(sp.get('engine_cc_max')));
  const [powerMin, setPowerMin] = useState(sp.get('engine_power_min') ?? '');
  const [powerMax, setPowerMax] = useState(sp.get('engine_power_max') ?? '');
  const [priceCurrency, setPriceCurrency] = useState(sp.get('price_currency') ?? 'UAH');
  // An example of the size the chosen currency has: dollars under «UAH» made people type dollars.
  const priceHint = priceCurrency === 'UAH' ? ['200000', '1200000'] : ['5000', '30000'];
  const [selects, setSelects] = useState(() => selectsFromUrl(sp));
  const extraCount = [fuel, transmission, bodyType, city, city && radius, mileageMax, engineMin.text, engineMax.text, powerMin, powerMax, ...Object.values(selects)].filter(Boolean).length;
  const moreId = `${baseId}-more`;
  const [moreOpen, setMoreOpen] = useState(
    ['fuel_type', 'transmission', 'body_type', 'city', 'mileage_max', 'engine_cc_min', 'engine_cc_max', 'engine_power_min', 'engine_power_max', 'imported_from_usa', ...SELECT_FILTERS.map((s) => s.key)]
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
    setCar(makeModelFromUrl(sp));
    setPickedMakes(pickedMakesFromUrl(sp));
    setEngineMin(volumeOfCc(sp.get('engine_cc_min'))); setEngineMax(volumeOfCc(sp.get('engine_cc_max')));
    setPowerMin(sp.get('engine_power_min') ?? ''); setPowerMax(sp.get('engine_power_max') ?? '');
    setYearMin(sp.get('year_min') ?? ''); setYearMax(sp.get('year_max') ?? '');
    setPriceMin(sp.get('price_min') ?? ''); setPriceMax(sp.get('price_max') ?? '');
    setPriceCurrency(sp.get('price_currency') ?? 'UAH');
    setFuel(sp.get('fuel_type') ?? ''); setTransmission(sp.get('transmission') ?? '');
    setBodyType(sp.get('body_type') ?? ''); setRegion(sp.get('region') ?? '');
    setCity(sp.get('city') ?? ''); setRadius(sp.get('radius_km') ?? ''); setMileageMax(sp.get('mileage_max') ?? '');
    setSearch(sp.get('search') ?? '');
    setSelects(selectsFromUrl(sp));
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

  // Посилання з ?city=<id>: підпис беремо зі швидкого списку області (великі міста), інакше — нейтральний.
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

  function buildQuery(): string {
    const p = new URLSearchParams();
    // a recognised value goes as an id, anything else as text (substring search on the server)
    const makeIds = [...new Set([...pickedMakes, car.makeId].filter(Boolean))];
    if (makeIds.length > 0) p.set('make_id', makeIds.join(','));
    else if (car.make) p.set('make', car.make);
    // a model belongs to one make, so it is not sent along with several
    if (pickedMakes.length === 0) {
      if (car.modelId) p.set('model_id', car.modelId);
      else if (car.model) p.set('model', car.model);
    }
    if (yearMin) p.set('year_min', yearMin);
    if (yearMax) p.set('year_max', yearMax);
    if (priceMin) p.set('price_min', priceMin);
    if (priceMax) p.set('price_max', priceMax);
    // UAH is the backend default; a currency without a price selects nothing.
    if ((priceMin || priceMax) && priceCurrency !== 'UAH') p.set('price_currency', priceCurrency);
    if (fuel) p.set('fuel_type', fuel);
    if (transmission) p.set('transmission', transmission);
    if (bodyType) p.set('body_type', bodyType);
    if (region) p.set('region', region);
    if (city) p.set('city', city);
    if (city && radius) p.set('radius_km', radius);
    if (mileageMax) p.set('mileage_max', mileageMax);
    // what is not a number goes as typed: the catalog then says that the filter is wrong
    for (const [key, { text, cc }] of [['engine_cc_min', engineMin], ['engine_cc_max', engineMax]] as const) {
      if (text.trim()) p.set(key, Number.isNaN(cc) ? text : String(cc));
    }
    if (powerMin) p.set('engine_power_min', powerMin);
    if (powerMax) p.set('engine_power_max', powerMax);
    if (search) p.set('search', search);
    for (const [key, value] of Object.entries(selects)) if (value) p.set(key, value);
    // Sorting lives next to the results (LocalSortSelect); keep the current one.
    const ordering = sp.get('ordering');
    if (ordering) p.set('ordering', ordering);
    return p.toString();
  }

  // The newest query asked for, whether or not its results are here yet.
  const latest = sent.at(-1) ?? spKey;
  const unapplied = useRef(false);

  function navigate(query: string, mode: 'push' | 'replace') {
    setSent([...sent, query]);
    startTransition(() => router[mode](query ? `/ua?${query}` : '/ua', { scroll: false }));
  }

  function commit(mode: 'push' | 'replace') {
    unapplied.current = false;
    const query = buildQuery();
    if (filterKey(query) !== filterKey(latest)) navigate(query, mode);
  }

  /** A half-typed number waits: applying it would only answer «wrong filter». The button and Enter still send it. */
  function autoCommit(mode: 'push' | 'replace') {
    const unfinished = [priceMin, priceMax].some((v) => numberError(v, { min: 0 }))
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
    // the city box filters by the picked option, not by the typed text
    if (field.getAttribute('role') !== 'combobox') touch(field instanceof HTMLSelectElement ? 'now' : 'later');
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    setEdit(null);
    commit('push');
    setOpen(false);
  }

  function reset() {
    setCar({ make: '', makeId: '', model: '', modelId: '' }); setYearMin(''); setYearMax('');
    setPriceMin(''); setPriceMax(''); setPriceCurrency('UAH'); setFuel(''); setTransmission('');
    setBodyType(''); setRegion(''); setCity(''); setRadius(''); setMileageMax('');
    setSearch('');
    setPickedMakes([]); setEngineMin(volumeOfCc(null)); setEngineMax(volumeOfCc(null)); setPowerMin(''); setPowerMax('');
    setSelects(selectsFromUrl(new URLSearchParams()));
    setOpen(false);
    setEdit(null);
    unapplied.current = false;
    if (latest) navigate('', 'push');
  }

  function addMake() {
    setPickedMakes([...new Set([...pickedMakes, car.makeId])]);
    setCar({ make: '', makeId: '', model: '', modelId: '' });
    touch('now');
  }

  /** A single make left goes back into the field, so its models can be chosen again. */
  function removeMake(id: string) {
    const rest = pickedMakes.filter((m) => m !== id);
    if (rest.length === 1 && !car.make) {
      setCar({ make: '', makeId: rest[0], model: '', modelId: '' });
      setPickedMakes([]);
    } else {
      setPickedMakes(rest);
    }
    touch('now');
  }

  // the chip shows what the results were found with, so it reads the URL and not the form
  const appliedRadius = sp.get('city') ? sp.get('radius_km') : null;
  function removeRadius() {
    setRadius('');
    touch('now');
  }

  const makeName = (id: string) => makes?.find((m) => String(m.id) === id)?.name ?? `Марка №${id}`;
  const canAddMake = car.makeId !== '' && pickedMakes.length < MAX_MAKES - 1;

  // Suggestions of the search field: makes first, then the models of the make already typed.
  const searchMake = makes?.find((m) => search.toLocaleLowerCase('uk').startsWith(`${m.name.toLocaleLowerCase('uk')} `));
  const searchModels = useModels(searchMake ? String(searchMake.id) : '');
  const suggestions = searchMake
    ? searchModels.map((m) => `${searchMake.name} ${m.name}`)
    : search.trim() ? (makes ?? []).map((m) => m.name) : [];

  const inputCls = FIELD_CLASS;
  const labelCls = FIELD_LABEL_CLASS;

  return (
    // the page dims the results while `data-pending` is here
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
          <label htmlFor={fid('f1')} className={labelCls}>Пошук</label>
          <Input id={fid('f1')} name="search" list={fid('search-options')} autoComplete="off" placeholder="Марка, модель..." value={search} onChange={e => setSearch(e.target.value)} />
          <datalist id={fid('search-options')}>
            {suggestions.map((name) => <option key={name} value={name} />)}
          </datalist>
        </div>
        <MakeModelSelect value={car} onChange={setCar} makes={makes} labelClassName={labelCls} modelDisabled={pickedMakes.length > 0} names={{ make: 'make', model: 'model' }} />
        <div>
          <label htmlFor={fid('f11')} className={labelCls}>Область</label>
          <select id={fid('f11')} name="region" className={inputCls} value={region} onChange={e => { setRegion(e.target.value); setCity(''); setCityOption(null); }}>
            <option value="">Вся Україна</option>
            {regions.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('f5')} className={labelCls}>Рік від</label>
          <Input id={fid('f5')} name="year_min" type="number" placeholder="2010" value={yearMin} onChange={e => setYearMin(e.target.value)} />
        </div>
        <div>
          <label htmlFor={fid('f6')} className={labelCls}>Рік до</label>
          <Input id={fid('f6')} name="year_max" type="number" placeholder="2024" value={yearMax} onChange={e => setYearMax(e.target.value)} />
        </div>
        <div>
          <label htmlFor={fid('f7')} className={labelCls}>Ціна від</label>
          <NumberInput id={fid('f7')} name="price_min" min={0} placeholder={priceHint[0]} value={priceMin} onValueChange={setPriceMin} />
        </div>
        <div>
          <label htmlFor={fid('f8')} className={labelCls}>Ціна до</label>
          <NumberInput id={fid('f8')} name="price_max" min={0} placeholder={priceHint[1]} value={priceMax} onValueChange={setPriceMax} />
        </div>
        <div>
          <label htmlFor={fid('f7c')} className={labelCls}>Валюта ціни</label>
          <select id={fid('f7c')} name="price_currency" className={inputCls} value={priceCurrency} onChange={e => setPriceCurrency(e.target.value)}>
            {CURRENCIES.map(c => <option key={c} value={c}>{c}</option>)}
          </select>
          {ratesDate && (sp.get('price_min') || sp.get('price_max')) && (
            <p className="mt-1 text-xs text-muted-foreground" data-testid="ua-rates-date">
              за курсом НБУ на {formatIsoDate(ratesDate)}
            </p>
          )}
        </div>
      </div>
      {(canAddMake || pickedMakes.length > 0 || appliedRadius) && (
        <div className="flex flex-wrap items-center gap-2">
          {appliedRadius && (
            <Button type="button" variant="outline" aria-label={`Прибрати радіус ${appliedRadius} км`} onClick={removeRadius}>
              {cityOption?.name ?? 'Населений пункт'} + {appliedRadius} км
              <X strokeWidth={ICON_STROKE} aria-hidden="true" />
            </Button>
          )}
          {pickedMakes.length > 0 && (
            <ul aria-label="Обрані марки" className="flex flex-wrap gap-2">
              {pickedMakes.map((id) => (
                <li key={id}>
                  <Button type="button" variant="outline" aria-label={`Прибрати марку ${makeName(id)}`} onClick={() => removeMake(id)}>
                    {makeName(id)}
                    <X strokeWidth={ICON_STROKE} aria-hidden="true" />
                  </Button>
                </li>
              ))}
            </ul>
          )}
          {canAddMake && (
            <Button type="button" variant="ghost" className="text-link" onClick={addMake}>
              <Plus strokeWidth={ICON_STROKE} aria-hidden="true" />
              Ще одна марка
            </Button>
          )}
          {pickedMakes.length > 0 && car.make && !car.makeId && (
            <p className="w-full text-xs text-muted-foreground">Марку, якої немає у списку, не буде враховано.</p>
          )}
        </div>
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
          <select id={fid('f4')} name="fuel_type" className={inputCls} value={fuel} onChange={e => setFuel(e.target.value)}>
            <option value="">Всі</option>
            {optionsOf(FUEL_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('f9')} className={labelCls}>КПП</label>
          <select id={fid('f9')} name="transmission" className={inputCls} value={transmission} onChange={e => setTransmission(e.target.value)}>
            <option value="">Всі</option>
            {optionsOf(TRANSMISSION_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={fid('f10')} className={labelCls}>Тип кузова</label>
          <select id={fid('f10')} name="body_type" className={inputCls} value={bodyType} onChange={e => setBodyType(e.target.value)}>
            <option value="">Всі</option>
            {optionsOf(BODY_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
        <div>
          <CityAutocomplete
            id={fid('f12')}
            label="Населений пункт"
            labelClassName={labelCls}
            inputClassName={inputCls}
            placeholder="Усі населені пункти"
            value={cityOption}
            regionId={region ? Number(region) : undefined}
            minChars={config?.city_search_min_chars ?? 2}
            limit={config?.city_search_limit ?? 20}
            onChange={(opt) => {
              touch(opt ? 'now' : 'blur');
              setCityOption(opt);
              setCity(opt ? String(opt.id) : '');
              if (opt) setRegion(String(opt.region));
            }}
          />
        </div>
        <div>
          <label htmlFor={fid('radius')} className={labelCls}>Радіус пошуку</label>
          <select id={fid('radius')} name="radius_km" className={`${inputCls} disabled:opacity-60`} disabled={!city} value={city ? radius : ''} onChange={e => setRadius(e.target.value)}>
            <option value="">{city ? 'Тільки це місто' : 'Спершу оберіть місто'}</option>
            {RADIUS_OPTIONS_KM.map(km => <option key={km} value={km}>+ {km} км</option>)}
          </select>
          {city && radius && (
            // CC BY 4.0 asks to name the source of the coordinates
            <p className="mt-1 text-xs text-muted-foreground">
              Відстань між містами, координати: <a href="https://www.geonames.org/" target="_blank" rel="noopener noreferrer" className="underline">GeoNames</a>, <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer" className="underline">CC BY 4.0</a>
            </p>
          )}
        </div>
        <div>
          <label htmlFor={fid('f13')} className={labelCls}>Пробіг до, км</label>
          <NumberInput id={fid('f13')} name="mileage_max" integer min={0} placeholder="200000" value={mileageMax} onValueChange={setMileageMax} />
        </div>
        <div>
          <label htmlFor={fid('engine-min')} className={labelCls}>Двигун від, л</label>
          <Input id={fid('engine-min')} inputMode="decimal" placeholder="1,6" value={engineMin.text} onChange={e => setEngineMin(volumeBound(e.target.value, 'min'))} />
        </div>
        <div>
          <label htmlFor={fid('engine-max')} className={labelCls}>Двигун до, л</label>
          <Input id={fid('engine-max')} inputMode="decimal" placeholder="3,0" value={engineMax.text} onChange={e => setEngineMax(volumeBound(e.target.value, 'max'))} />
        </div>
        <div>
          <label htmlFor={fid('power-min')} className={labelCls}>Потужність від, к.с.</label>
          <Input id={fid('power-min')} name="engine_power_min" type="number" min={0} placeholder="100" value={powerMin} onChange={e => setPowerMin(e.target.value)} />
        </div>
        <div>
          <label htmlFor={fid('power-max')} className={labelCls}>Потужність до, к.с.</label>
          <Input id={fid('power-max')} name="engine_power_max" type="number" min={0} placeholder="200" value={powerMax} onChange={e => setPowerMax(e.target.value)} />
        </div>
        {SELECT_FILTERS.map(({ key, label, options }) => (
          <div key={key}>
            <label htmlFor={fid(key)} className={labelCls}>{label}</label>
            <select id={fid(key)} name={key} className={inputCls} value={selects[key]} onChange={e => setSelects({ ...selects, [key]: e.target.value })}>
              <option value="">Всі</option>
              {options.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </div>
        ))}
      </div>
      <div className={`flex flex-wrap gap-3 border-t pt-4 ${hydrated && activeCount === 0 ? 'md:hidden' : ''}`}>
        {/* with JavaScript the filters apply by themselves: the button only closes the panel of a phone */}
        <Button type="submit" className={`px-6 font-medium ${hydrated ? 'md:hidden' : ''}`}>
          {!hydrated ? 'Застосувати' : pending || count === null ? 'Показати оголошення' : `Показати ${listingsCount(count)}`}
        </Button>
        {activeCount > 0 && (
          <Button type="button" variant="outline" onClick={reset}>
            Скинути фільтри
          </Button>
        )}
      </div>
      </form>
    </Card>
  );
}
