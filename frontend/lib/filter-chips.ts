/** The applied filters of /ua as removable chips: what each one says and what removing it takes out of the URL. */
import { SELECT_FILTERS } from '@/components/local/filter-form';
import { volumeOfCc } from './engine-volume';
import { BODY_LABELS, FUEL_LABELS, TRANSMISSION_LABELS } from './labels';

export interface FilterChip {
  id: string;
  text: string;
  /** Accessible name of the button. */
  label: string;
  /** The address without this filter. */
  without: string;
}

export interface ChipNames {
  make: (id: string) => string;
  /** Empty while the list of models is not loaded. */
  model: string;
  region: (id: string) => string;
  city: string;
}

export function filterChips(query: string, names: ChipNames): FilterChip[] {
  const params = new URLSearchParams(query);
  const chips: FilterChip[] = [];
  const add = (id: string, text: string, keys: string[], change?: (p: URLSearchParams) => void, label?: string) => {
    const next = new URLSearchParams(params);
    keys.forEach((key) => next.delete(key));
    next.delete('page');
    change?.(next);
    chips.push({ id, text, label: label ?? `Прибрати фільтр «${text}»`, without: next.toString() });
  };
  const simple = (key: string, text: (value: string) => string | undefined) => {
    const value = params.get(key);
    if (value) add(key, text(value) ?? value, [key]);
  };

  const makeIds = (params.get('make_id') ?? '').split(',').filter(Boolean);
  for (const id of makeIds) {
    const rest = makeIds.filter((other) => other !== id);
    const name = names.make(id);
    add(`make_id-${id}`, name, rest.length ? [] : ['make_id', 'model_id', 'model'],
      rest.length ? (p) => p.set('make_id', rest.join(',')) : undefined, `Прибрати марку ${name}`);
  }
  const make = params.get('make');
  if (make) add('make', make, ['make', 'model_id', 'model'], undefined, `Прибрати марку ${make}`);
  const model = params.get('model') ?? (params.get('model_id') ? names.model || 'Обрана модель' : '');
  if (model) add('model', model, ['model', 'model_id']);

  simple('search', (v) => `«${v}»`);
  simple('region', names.region);
  if (params.get('city')) {
    add('city', names.city, ['city', 'radius_km']);
    const radius = params.get('radius_km');
    if (radius) add('radius_km', `${names.city} + ${radius} км`, ['radius_km'], undefined, `Прибрати радіус ${radius} км`);
  }
  const currency = params.get('price_currency') ?? 'UAH';
  simple('year_min', (v) => `Рік від ${v}`);
  simple('year_max', (v) => `Рік до ${v}`);
  simple('price_min', (v) => `Ціна від ${v} ${currency}`);
  simple('price_max', (v) => `Ціна до ${v} ${currency}`);
  simple('fuel_type', (v) => FUEL_LABELS[v]);
  simple('transmission', (v) => TRANSMISSION_LABELS[v]);
  simple('body_type', (v) => BODY_LABELS[v]);
  simple('mileage_max', (v) => `Пробіг до ${v} км`);
  simple('engine_cc_min', (v) => `Двигун від ${volumeOfCc(v).text} л`);
  simple('engine_cc_max', (v) => `Двигун до ${volumeOfCc(v).text} л`);
  simple('engine_power_min', (v) => `Від ${v} к.с.`);
  simple('engine_power_max', (v) => `До ${v} к.с.`);
  // links made before 9.65
  simple('imported_from_usa', () => 'Пригнано зі США');
  for (const filter of SELECT_FILTERS) {
    simple(filter.key, (v) => {
      const option = filter.options.find((o) => o.value === v)?.label;
      return option && `${filter.label}: ${option}`;
    });
  }
  return chips;
}
