/**
 * Parameters of the /ua catalog filter that are counted in the counter (without `page` and `ordering` — they
 * are not a selection).
 */
export const COUNTED_FILTER_KEYS = [
  'make_id', 'model_id', 'make', 'model', 'year_min', 'year_max', 'price_min', 'price_max',
  'fuel_type', 'transmission', 'body_type', 'region', 'city',
  'mileage_max', 'drive_type', 'color', 'customs_cleared', 'accident', 'imported_from_usa', 'import_origin', 'doors', 'search',
  'engine_cc_min', 'engine_cc_max', 'with_photos', 'seller_type',
  'was_taxi', 'exchange', 'engine_power_min', 'engine_power_max',
] as const;

/** Radiuses of «city + N km» in km, the same list as the backend's (9.8). Not counted: without a city it selects nothing. */
export const RADIUS_OPTIONS_KM = ['25', '50', '100', '200'] as const;

/** The number of non-empty filter parameters. `get` — `sp.get`, or reading from the page's searchParams. */
export function countActiveFilters(get: (key: string) => string | string[] | null | undefined): number {
  return COUNTED_FILTER_KEYS.filter((k) => {
    const raw = get(k);
    const v = Array.isArray(raw) ? raw[0] : raw;
    return v !== undefined && v !== null && v !== '';
  }).length;
}

/** A year still being typed («20»): it must not be applied on the way. */
export const isIncompleteYear = (text: string) => text !== '' && !/^\d{4}$/.test(text);
