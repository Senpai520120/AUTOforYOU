import { volumeOfCc } from '@/lib/engine-volume';
import { DOOR_COUNTS, DOORS_LABEL, IMPORT_ORIGIN_FROM, COLOR_LABELS, DRIVE_LABELS, optionsOf } from '@/lib/labels';
import type { MakeModel } from './MakeModelSelect';

/** The fields of the catalog filter form and the way they map to the address and back. */

type Params = { get: (key: string) => string | null };

/** 8.3: the selects of «more filters» that go to the URL as they are. */
export const SELECT_FILTERS = [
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

function selectsFromUrl(sp: Params): Record<string, string> {
  const selects = Object.fromEntries(SELECT_FILTERS.map(({ key }) => [key, sp.get(key) ?? '']));
  // links and saved searches made before 9.65
  if (!selects.import_origin && sp.get('imported_from_usa') === 'true') selects.import_origin = 'usa';
  return selects;
}

function makeIdsFromUrl(sp: Params): string[] {
  return (sp.get('make_id') ?? '').split(',').filter(Boolean);
}

/** A single make fills the field; several are shown as picked makes above an empty field. */
function makeModelFromUrl(sp: Params): MakeModel {
  const ids = makeIdsFromUrl(sp);
  return {
    make: sp.get('make') ?? '', makeId: ids.length === 1 ? ids[0] : '',
    model: sp.get('model') ?? '', modelId: sp.get('model_id') ?? '',
  };
}

function pickedMakesFromUrl(sp: Params): string[] {
  const ids = makeIdsFromUrl(sp);
  return ids.length > 1 ? ids : [];
}

export const NO_CAR: MakeModel = { make: '', makeId: '', model: '', modelId: '' };

export function formFromUrl(sp: Params) {
  return {
    car: makeModelFromUrl(sp),
    pickedMakes: pickedMakesFromUrl(sp),
    yearMin: sp.get('year_min') ?? '',
    yearMax: sp.get('year_max') ?? '',
    priceMin: sp.get('price_min') ?? '',
    priceMax: sp.get('price_max') ?? '',
    priceCurrency: sp.get('price_currency') ?? 'UAH',
    fuel: sp.get('fuel_type') ?? '',
    transmission: sp.get('transmission') ?? '',
    bodyType: sp.get('body_type') ?? '',
    region: sp.get('region') ?? '',
    city: sp.get('city') ?? '',
    radius: sp.get('radius_km') ?? '',
    mileageMax: sp.get('mileage_max') ?? '',
    search: sp.get('search') ?? '',
    engineMin: volumeOfCc(sp.get('engine_cc_min')),
    engineMax: volumeOfCc(sp.get('engine_cc_max')),
    powerMin: sp.get('engine_power_min') ?? '',
    powerMax: sp.get('engine_power_max') ?? '',
    selects: selectsFromUrl(sp),
  };
}

export type FilterForm = ReturnType<typeof formFromUrl>;

/** `ordering` is chosen next to the results, not in the form. */
export function buildQuery(form: FilterForm, ordering: string | null): string {
  const {
    car, pickedMakes, yearMin, yearMax, priceMin, priceMax, priceCurrency, fuel, transmission, bodyType,
    region, city, radius, mileageMax, search, engineMin, engineMax, powerMin, powerMax, selects,
  } = form;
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
  if (ordering) p.set('ordering', ordering);
  return p.toString();
}

/** The same filters in another order or on another page are not a new search. */
export function filterKey(query: string): string {
  const p = new URLSearchParams(query);
  p.delete('page');
  p.sort();
  return p.toString();
}
