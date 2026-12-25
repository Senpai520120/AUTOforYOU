/** The calculator form: reading it from the address, checking it, turning it into API inputs. */
import type { CalcInputs } from '@/api/pricing';
import { numberFormatError } from '@/lib/number-input';
import type { CalcOption, CalcRatesResponse } from '@/lib/types';

// Числові поля в стані форми — рядки: порожнє поле лишається порожнім (не 0), спрацьовує required.
export type CalcForm = Omit<CalcInputs, 'engine_cc' | 'vehicle_year' | 'battery_capacity_kwh' | 'ua_delivery_rate' | 'us_state'
  | 'hybrid_engine' | 'repair_rate' | 'repair_min_usd' | 'repair_max_usd'> & {
  hybrid_engine: string;  // sent for hybrids only
  engine_cc: string;
  vehicle_year: string;
  battery_capacity_kwh: string;
  ua_delivery_rate: string;  // '' — не обрано
  us_state: string;  // '' — the region is chosen by hand
  repair_choice: string;  // '' — без ремонту, OWN_REPAIR — власна оцінка, інакше id типу пошкодження
  repair_min_usd: string;
  repair_max_usd: string;
};

/** The next model year is on sale already. */
export const maxYear = () => new Date().getFullYear() + 1;

export const OWN_REPAIR = 'own';

// A hybrid is taxed as the engine it has, so the form asks which one.
export const HYBRID_FUELS = ['hybrid', 'phev'];
export const HYBRID_ENGINES: CalcOption[] = [{ value: 'petrol', label: 'Бензиновий' }, { value: 'diesel', label: 'Дизельний' }];

// Списків значень тут немає (09-C1): усі select'и будуються з GET /api/v1/pricing/rates/.
function pick(options: CalcOption[], wanted: string | null | undefined): string {
  if (wanted && options.some(o => o.value === wanted)) return wanted;
  return options[0]?.value ?? '';
}

// 10.17: без query числові поля порожні (підказка — у placeholder), щоб не підсовувати чужі значення.
// Зі сторінки лота (?listing) ціна теж порожня: ціни аукціону в лота немає (09-Q3).

/** Ціна з query: число > 0 і не більше 1 000 000, інакше ігнорується (порожньо = типове значення). */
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

export function initialForm(data: CalcRatesResponse, params: URLSearchParams): CalcForm {
  const o = data.options;
  const usPort = pick(o.us_ports, params.get('us_port'));
  const euChoices = o.eu_ports.filter(p => o.us_ports.find(u => u.value === usPort)?.eu_ports.includes(p.value));
  const usState = params.get('us_state') ?? '';
  return {
    auction_price_usd: priceFromQuery(params.get('auction_price_usd')) ?? '',
    engine_cc: volumeFromQuery(params.get('engine_cc')),
    fuel_type: pick(o.fuel_types, params.get('fuel_type')),
    vehicle_year: params.get('vehicle_year') ?? params.get('year') ?? '',
    hybrid_engine: pick(HYBRID_ENGINES, params.get('hybrid_engine')),
    battery_capacity_kwh: params.get('battery_capacity_kwh') ?? '',
    auction: pick(o.auctions, params.get('auction')),
    auction_location: pick(o.auction_locations.filter(l => l.us_ports.includes(usPort)), params.get('auction_location')),
    us_port: usPort,
    eu_port: pick(euChoices, params.get('eu_port')),
    member_type: pick(o.member_types, params.get('member_type') ?? o.defaults.member_type),
    payment_type: pick(o.payment_types, params.get('payment_type') ?? o.defaults.payment_type),
    title_type: pick(o.title_types, params.get('title_type') ?? o.defaults.title_type),
    ua_delivery_rate: params.get('ua_delivery_rate') ?? '',
    us_state: o.us_states?.some(s => s.value === usState) ? usState : '',
    repair_choice: repairChoiceFromQuery(data, params),
    repair_min_usd: params.get('repair_min_usd') ?? '',
    repair_max_usd: params.get('repair_max_usd') ?? '',
  };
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
    engine_cc: engine_cc === '' ? 0 : Number(engine_cc),  // порожній об'єм допустимий лише для електро
    vehicle_year: Number(vehicle_year),
    ...(requiresBattery ? { battery_capacity_kwh } : {}),
  };
}

/** Клієнтська перевірка обов'язкових полів: ті самі межі й тексти, що на сервері (CalculateInputSerializer). */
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
