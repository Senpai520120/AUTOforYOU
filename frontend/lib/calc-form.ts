/** The calculator form: reading it from the address, checking it, turning it into API inputs. */
import type { CalcInputs } from '@/api/pricing';
import { numberFormatError } from '@/lib/number-input';
import type { CalcOption, CalcRatesResponse } from '@/lib/types';

// The numeric fields in the form state are strings: an empty field stays empty (not 0), so required triggers.
export type CalcForm = Omit<CalcInputs, 'engine_cc' | 'vehicle_year' | 'battery_capacity_kwh' | 'ua_delivery_rate' | 'us_state'
  | 'hybrid_engine' | 'repair_rate' | 'repair_min_usd' | 'repair_max_usd'> & {
  hybrid_engine: string;  // sent for hybrids only
  engine_cc: string;
  vehicle_year: string;
  battery_capacity_kwh: string;
  ua_delivery_rate: string;  // '' — not selected
  us_state: string;  // '' — the region is chosen by hand
  repair_choice: string;  // '' — without repair, OWN_REPAIR — own estimate, otherwise the damage type id
  repair_min_usd: string;
  repair_max_usd: string;
};

/** The next model year is on sale already. */
export const maxYear = () => new Date().getFullYear() + 1;

export const OWN_REPAIR = 'own';

// A hybrid is taxed as the engine it has, so the form asks which one.
export const HYBRID_FUELS = ['hybrid', 'phev'];
export const HYBRID_ENGINES: CalcOption[] = [{ value: 'petrol', label: 'Бензиновий' }, { value: 'diesel', label: 'Дизельний' }];

// There are no lists of values here (09-C1): all selects are built from GET /api/v1/pricing/rates/.
function pick(options: CalcOption[], ...wanted: (string | null | undefined)[]): string {
  return wanted.find(value => value && options.some(o => o.value === value)) ?? options[0]?.value ?? '';
}

// 10.17: without a query the numeric fields are empty (the hint is in the placeholder), so no foreign values
// are suggested.
// From a lot page (?listing) the price is also empty: the lot has no auction price (09-Q3).

/**
 * Price from the query: a number > 0 and not more than 1 000 000, otherwise it is ignored (empty = the
 * default value).
 */
function priceFromQuery(raw: string | null): string | null {
  if (!raw || !/^\d{1,7}(\.\d{1,2})?$/.test(raw)) return null;
  const n = Number(raw);
  return n > 0 && n <= 1_000_000 ? String(n) : null;
}

/** Whole cm³ above zero; anything else leaves the volume unpicked. */
function volumeFromQuery(raw: string | null): string {
  return raw && /^[1-9]\d{0,4}$/.test(raw) ? raw : '';
}

/** Which repair option a link asks for. */
function repairChoiceFromQuery(data: CalcRatesResponse, params: URLSearchParams): string {
  if (params.get('repair_min_usd') || params.get('repair_max_usd')) return OWN_REPAIR;
  const wanted = params.get('repair_rate');
  return data.repair_cost_ranges?.some(r => String(r.id) === wanted) ? wanted! : '';
}

// The auction fee choices, each narrowing the ones after it.
export const TIER_KEYS = ['auction', 'member_type', 'payment_type', 'title_type'] as const;
export type TierKey = typeof TIER_KEYS[number];

/** The values of one choice that have a fee tier with the choices before it; null - nothing to narrow by. */
export function tierValues(form: CalcForm, options: CalcRatesResponse['options'], key: TierKey): string[] | null {
  if (!options.combinations?.length) return null;
  const earlier = TIER_KEYS.slice(0, TIER_KEYS.indexOf(key));
  return options.combinations.filter(c => earlier.every(k => c[k] === form[k])).map(c => c[key]);
}

/** A choice without a fee tier gives way to the default one if it has a tier, otherwise to the first one that has. */
export function withTier(form: CalcForm, options: CalcRatesResponse['options']): CalcForm {
  return TIER_KEYS.reduce((moved, key) => {
    const values = tierValues(moved, options, key);
    if (!values || values.includes(moved[key] ?? '')) return moved;
    const fallback = key === 'auction' ? null : options.defaults[key];
    return { ...moved, [key]: fallback && values.includes(fallback) ? fallback : values[0] };
  }, form);
}

export function initialForm(data: CalcRatesResponse, params: URLSearchParams): CalcForm {
  const o = data.options;
  // Untouched, the route is the general estimate one, the same as on the home and model pages.
  const usPort = pick(o.us_ports, params.get('us_port'), o.defaults.us_port);
  const euChoices = o.eu_ports.filter(p => o.us_ports.find(u => u.value === usPort)?.eu_ports.includes(p.value));
  const usState = params.get('us_state') ?? '';
  return withTier({
    auction_price_usd: priceFromQuery(params.get('auction_price_usd')) ?? '',
    engine_cc: volumeFromQuery(params.get('engine_cc')),
    fuel_type: pick(o.fuel_types, params.get('fuel_type')),
    vehicle_year: params.get('vehicle_year') ?? params.get('year') ?? '',
    hybrid_engine: pick(HYBRID_ENGINES, params.get('hybrid_engine')),
    battery_capacity_kwh: params.get('battery_capacity_kwh') ?? '',
    auction: pick(o.auctions, params.get('auction')),
    auction_location: pick(o.auction_locations.filter(l => l.us_ports.includes(usPort)), params.get('auction_location'), o.defaults.auction_location),
    us_port: usPort,
    eu_port: pick(euChoices, params.get('eu_port'), o.defaults.eu_port),
    member_type: pick(o.member_types, params.get('member_type') ?? o.defaults.member_type),
    payment_type: pick(o.payment_types, params.get('payment_type') ?? o.defaults.payment_type),
    title_type: pick(o.title_types, params.get('title_type') ?? o.defaults.title_type),
    ua_delivery_rate: params.get('ua_delivery_rate') ?? '',
    us_state: o.us_states?.some(s => s.value === usState) ? usState : '',
    repair_choice: repairChoiceFromQuery(data, params),
    repair_min_usd: params.get('repair_min_usd') ?? '',
    repair_max_usd: params.get('repair_max_usd') ?? '',
  }, o);
}

export function withUsPort(form: CalcForm, options: CalcRatesResponse['options'], port: string): CalcForm {
  const eu = options.us_ports.find(p => p.value === port)?.eu_ports ?? [];
  return { ...form, us_port: port, eu_port: eu.includes(form.eu_port) ? form.eu_port : (eu[0] ?? '') };
}

/** A port without a route from the location is swapped for one that has it. */
export function withLocation(form: CalcForm, options: CalcRatesResponse['options'], location: string): CalcForm {
  const ports = options.auction_locations.find(l => l.value === location)?.us_ports;
  const moved = { ...form, auction_location: location };
  return ports ? withUsPort(moved, options, ports.includes(form.us_port) ? form.us_port : ports[0]) : moved;
}

export function toInputs(form: CalcForm, requiresBattery: boolean): CalcInputs {
  const { battery_capacity_kwh, engine_cc, vehicle_year, hybrid_engine, ua_delivery_rate, us_state,
    repair_choice, repair_min_usd, repair_max_usd, ...rest } = form;
  return {
    ...rest,
    ...(HYBRID_FUELS.includes(rest.fuel_type) ? { hybrid_engine } : {}),
    ...(repair_choice === OWN_REPAIR ? { repair_min_usd, repair_max_usd } : {}),
    ...(repair_choice && repair_choice !== OWN_REPAIR ? { repair_rate: Number(repair_choice) } : {}),
    ...(us_state ? { us_state } : {}),
    ...(ua_delivery_rate ? { ua_delivery_rate: Number(ua_delivery_rate) } : {}),
    engine_cc: engine_cc === '' ? 0 : Number(engine_cc),  // an empty engine volume is allowed only for electric
    vehicle_year: Number(vehicle_year),
    ...(requiresBattery ? { battery_capacity_kwh } : {}),
  };
}

/**
 * Client-side check of the required fields: the same limits and texts as on the server
 * (CalculateInputSerializer).
 */
export function validateForm(form: CalcForm, requiresBattery: boolean): Record<string, string> {
  const errors: Record<string, string> = {};
  const price = form.auction_price_usd.trim();
  if (price === '' || Number.isNaN(Number(price))) errors.auction_price_usd = 'Вкажіть ціну аукціону ($).';
  else if (Number(price) < 0) errors.auction_price_usd = "Ціна аукціону не може бути від'ємною.";
  else if (Number(price) > 99_999_999) errors.auction_price_usd = 'Ціна аукціону завелика.';

  const cc = form.engine_cc.trim();
  if (requiresBattery) {
    if (cc !== '' && (Number(cc) < 0 || Number(cc) > 10000)) errors.engine_cc = "Об'єм двигуна має бути від 0 до 10000 см³.";
    const kwh = form.battery_capacity_kwh.trim();
    if (kwh === '' || !(Number(kwh) > 0)) errors.battery_capacity_kwh = 'Вкажіть ємність батареї (кВт·год).';
    else if (Number(kwh) > 300) errors.battery_capacity_kwh = 'Ємність батареї не може перевищувати 300 кВт·год.';
  } else if (cc === '' || !(Number(cc) >= 1)) {
    errors.engine_cc = "Оберіть об'єм двигуна.";
  } else if (Number(cc) > 10000) {
    errors.engine_cc = "Об'єм двигуна не може перевищувати 10000 см³.";
  }

  const year = form.vehicle_year.trim();
  if (year === '') errors.vehicle_year = 'Вкажіть рік випуску.';
  else if (!(Number(year) >= 1990 && Number(year) <= maxYear())) errors.vehicle_year = `Рік випуску має бути від 1990 до ${maxYear()}.`;

  if (form.repair_choice === OWN_REPAIR) {
    const low = form.repair_min_usd.trim();
    const high = form.repair_max_usd.trim();
    if (low === '' || !(Number(low) >= 0)) errors.repair_min_usd = 'Вкажіть суму ремонту «від» ($).';
    if (high === '' || !(Number(high) >= 0)) errors.repair_max_usd = 'Вкажіть суму ремонту «до» ($).';
    else if (Number(high) < Number(low)) errors.repair_max_usd = 'Сума «до» не може бути меншою за суму «від».';
  }
  // «abc» passes the range checks above but must not reach the API.
  const typed = [['auction_price_usd', false], ['battery_capacity_kwh', false],
    ...(form.repair_choice === OWN_REPAIR ? [['repair_min_usd', false], ['repair_max_usd', false]] as const : [])] as const;
  for (const [name, integer] of typed) {
    const wrong = numberFormatError(form[name], integer);
    if (wrong && (name !== 'battery_capacity_kwh' || requiresBattery)) errors[name] = wrong;
  }
  return errors;
}
