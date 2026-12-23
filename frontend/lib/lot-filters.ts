/** Catalogue params a lot subscription keeps: SAVED_LOT_FILTERS in listings/filters.py. */
const SAVED_LOT_FILTERS = [
  'currency', 'min_price', 'max_price', 'make', 'model', 'year_min', 'year_max',
  'fuel_type', 'source_auction', 'damage', 'search',
] as const;

/** The subscription filters of a /listings URL; empty when nothing narrows the choice. */
export function lotFiltersFromUrl(params: { get: (key: string) => string | null }): Record<string, string> {
  const filters: Record<string, string> = {};
  for (const key of SAVED_LOT_FILTERS) {
    const value = params.get(key)?.trim();
    if (value) filters[key] = value;
  }
  // A bare currency is not a choice of a car.
  if (Object.keys(filters).every((key) => key === 'currency')) return {};
  // The catalogue asks for the price in dollars: keep that, or lots in other currencies would match by number.
  if ((filters.min_price || filters.max_price) && !filters.currency) filters.currency = 'USD';
  return filters;
}
