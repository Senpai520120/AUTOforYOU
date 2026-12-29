import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/api/client';
import type { CalcRatesResponse } from '@/lib/types';
import { describeCalcError, percentFromDecimal } from './calc-errors';
import { HYBRID_ENGINES, initialForm, maxYear, OWN_REPAIR, tierValues, toInputs, validateForm, withLocation, withTier, type CalcForm } from './calc-form';

const option = (value: string) => ({ value, label: value });
const RATES = {
  repair_cost_ranges: [{ id: 7 }, { id: 8 }],
  options: {
    fuel_types: ['petrol', 'electric', 'hybrid'].map(option), auctions: ['copart', 'iaai'].map(option),
    us_ports: [{ ...option('nj'), eu_ports: ['klaipeda', 'odesa'] }, { ...option('ca'), eu_ports: ['odesa'] }],
    eu_ports: ['bremen', 'klaipeda', 'odesa'].map(option),
    auction_locations: [{ ...option('east'), us_ports: ['nj'] }, { ...option('west'), us_ports: ['ca'] }, { ...option('north'), us_ports: ['nj'] }],
    member_types: ['basic', 'premium'].map(option), payment_types: ['card', 'wire'].map(option), title_types: ['clean', 'salvage'].map(option),
    us_states: ['NJ', 'CA'].map(option), defaults: { member_type: 'premium', payment_type: 'wire', title_type: 'salvage' },
  },
} as unknown as CalcRatesResponse;
const form = (query = '', rates = RATES) => initialForm(rates, new URLSearchParams(query));
const filled = (fields: Partial<CalcForm> = {}): CalcForm => ({ ...form('auction_price_usd=8000&engine_cc=2000&year=2020'), ...fields });

beforeEach(() => { vi.useFakeTimers({ now: new Date('2026-12-21T12:00:00Z') }); });
afterEach(() => { vi.useRealTimers(); });

describe('the first look of the form', () => {
  it('numbers are empty, choices are the first or the default ones', () => {
    expect(form()).toEqual({
      auction_price_usd: '', engine_cc: '', vehicle_year: '', battery_capacity_kwh: '', ua_delivery_rate: '', us_state: '', repair_choice: '',
      repair_min_usd: '', repair_max_usd: '', fuel_type: 'petrol', hybrid_engine: 'petrol', auction: 'copart', auction_location: 'east', us_port: 'nj',
      eu_port: 'klaipeda', member_type: 'premium', payment_type: 'wire', title_type: 'salvage',
    });
  });
  it('an untouched route is the one the server offers, a link still wins', () => {
    const offered = { ...RATES, options: { ...RATES.options, defaults: { ...RATES.options.defaults, auction_location: 'north', us_port: 'nj', eu_port: 'odesa' } } };
    expect(form('', offered)).toMatchObject({ auction_location: 'north', us_port: 'nj', eu_port: 'odesa' });
    expect(form('auction_location=east&eu_port=klaipeda', offered)).toMatchObject({ auction_location: 'east', eu_port: 'klaipeda' });
    expect(form('us_port=xx', offered)).toMatchObject({ us_port: 'nj' });
    expect(form('', { ...offered, options: { ...offered.options, defaults: { ...offered.options.defaults, us_port: 'ca' } } }))
      .toMatchObject({ us_port: 'ca', auction_location: 'west' });
  });
  it('a location changed by hand moves a port that has no route from it', () => {
    expect(withLocation(filled(), RATES.options, 'west')).toMatchObject({ auction_location: 'west', us_port: 'ca', eu_port: 'odesa' });
    expect(withLocation(filled(), RATES.options, 'north')).toMatchObject({ auction_location: 'north', us_port: 'nj', eu_port: 'klaipeda' });
    expect(withLocation(filled(), RATES.options, 'mars')).toMatchObject({ auction_location: 'mars', us_port: 'nj' });
  });
  it('a link fills everything it names', () => {
    const query = {
      auction_price_usd: '8000.5', engine_cc: '2000', fuel_type: 'hybrid', vehicle_year: '2020', hybrid_engine: 'diesel', battery_capacity_kwh: '75.5',
      auction: 'iaai', auction_location: 'west', us_port: 'ca', eu_port: 'odesa', member_type: 'basic', payment_type: 'card', title_type: 'clean',
      ua_delivery_rate: '3', us_state: 'CA', repair_min_usd: '100', repair_max_usd: '200',
    };
    expect(form(new URLSearchParams(query).toString())).toEqual({ ...query, repair_choice: OWN_REPAIR });
  });
  it('a choice that does not exist or does not fit the port gives way to a real one', () => {
    expect(form('fuel_type=coal&us_state=XX&auction_location=west&eu_port=bremen&member_type=vip')).toMatchObject({
      fuel_type: 'petrol', us_state: '', auction_location: 'east', eu_port: 'klaipeda', member_type: 'basic',
    });
    expect(form('us_port=ca')).toMatchObject({ us_port: 'ca', eu_port: 'odesa', auction_location: 'west' });
    const empty = { ...RATES, repair_cost_ranges: undefined, options: { ...RATES.options, us_ports: [], us_states: undefined } } as unknown as CalcRatesResponse;
    expect(form('us_state=CA&repair_rate=7', empty)).toMatchObject({ us_port: '', eu_port: '', auction_location: '', us_state: '', repair_choice: '' });
  });
  it.each([['8000', '8000'], ['1000000', '1000000'], ['1000000.01', ''], ['1000001', ''], ['0', ''], ['0.01', '0.01'], ['-5', ''], ['8000.123', ''], ['1e3', ''], ['x8000', ''], ['12345678', '']])(
    'the price of a link %s', (raw, price) => expect(form(`auction_price_usd=${raw}`).auction_price_usd).toBe(price));
  it.each([['2000', '2000'], ['99999', '99999'], ['100000', ''], ['0', ''], ['1.6', ''], ['x1', ''], ['1x', ''], ['5', '5']])(
    'the volume of a link %s', (raw, cc) => expect(form(`engine_cc=${raw}`).engine_cc).toBe(cc));
  it('year and repair of a link', () => {
    expect(form('year=2019').vehicle_year).toBe('2019');
    expect(form('year=2019&vehicle_year=2018').vehicle_year).toBe('2018');
    expect([form('repair_rate=7').repair_choice, form('repair_rate=9').repair_choice]).toEqual(['7', '']);
    expect([form('repair_min_usd=1').repair_choice, form('repair_max_usd=1&repair_rate=7').repair_choice]).toEqual([OWN_REPAIR, OWN_REPAIR]);
  });
});

describe('what goes to the server', () => {
  const REST = { fuel_type: 'petrol', auction: 'copart', auction_location: 'east', us_port: 'nj', eu_port: 'klaipeda', member_type: 'premium', payment_type: 'wire', title_type: 'salvage' };
  it('numbers as numbers, nothing that was not chosen', () => {
    expect(toInputs(filled(), false)).toEqual({ ...REST, auction_price_usd: '8000', engine_cc: 2000, vehicle_year: 2020 });
  });
  it('an electric car: the battery, and no engine', () => {
    expect(toInputs(filled({ fuel_type: 'electric', engine_cc: '', battery_capacity_kwh: '75' }), true)).toEqual({
      ...REST, fuel_type: 'electric', auction_price_usd: '8000', engine_cc: 0, vehicle_year: 2020, battery_capacity_kwh: '75',
    });
  });
  it.each(['hybrid', 'phev'])('%s names its engine', (fuel) => {
    expect(toInputs(filled({ fuel_type: fuel, hybrid_engine: 'diesel' }), false)).toMatchObject({ hybrid_engine: 'diesel' });
  });
  it('delivery, state and repair when they are chosen', () => {
    expect(toInputs(filled({ ua_delivery_rate: '3', us_state: 'NJ', repair_choice: '7', repair_min_usd: '1' }), false)).toEqual({
      ...REST, auction_price_usd: '8000', engine_cc: 2000, vehicle_year: 2020, ua_delivery_rate: 3, us_state: 'NJ', repair_rate: 7,
    });
    expect(toInputs(filled({ repair_choice: OWN_REPAIR, repair_min_usd: '100', repair_max_usd: '200' }), false)).toEqual({
      ...REST, auction_price_usd: '8000', engine_cc: 2000, vehicle_year: 2020, repair_min_usd: '100', repair_max_usd: '200',
    });
  });
  it('the engine of a hybrid is petrol or diesel', () => expect(HYBRID_ENGINES.map((e) => e.value)).toEqual(['petrol', 'diesel']));
});

describe('the check before sending', () => {
  const errors = (fields: Partial<CalcForm>, battery = false) => validateForm(filled(fields), battery);
  it('a filled form has no errors', () => {
    expect(errors({})).toEqual({});
    expect(errors({ engine_cc: '', battery_capacity_kwh: '75,5'.replace(',', '.') }, true)).toEqual({});
    expect(errors({ battery_capacity_kwh: 'abc' })).toEqual({});
    expect(maxYear()).toBe(2027);
  });
  it('an empty form names every field at once', () => {
    expect(errors({ auction_price_usd: ' ', engine_cc: ' ', vehicle_year: ' ' })).toEqual({
      auction_price_usd: 'Вкажіть ціну аукціону ($).', engine_cc: "Оберіть об'єм двигуна.", vehicle_year: 'Вкажіть рік випуску.',
    });
  });
  it.each([
    ['0', undefined], ['99999999', undefined], ['100000000', 'Ціна аукціону завелика.'], ['-1', "Ціна аукціону не може бути від'ємною."],
    ['abc', 'Вкажіть число цифрами, наприклад 12 500.'], ['10.555', 'Після коми не більше двох цифр, тисячі відділяйте пробілом.'],
  ])('price %s', (price, error) => expect(errors({ auction_price_usd: price }).auction_price_usd).toBe(error));
  it.each([['1', undefined], ['10000', undefined], ['10001', "Об'єм двигуна не може перевищувати 10000 см³."], ['0', "Оберіть об'єм двигуна."], ['abc', "Оберіть об'єм двигуна."]])(
    'engine %s', (cc, error) => expect(errors({ engine_cc: cc }).engine_cc).toBe(error));
  it.each([['', undefined], ['0', undefined], ['10000', undefined], ['10001', "Об'єм двигуна має бути від 0 до 10000 см³."], ['-1', "Об'єм двигуна має бути від 0 до 10000 см³."]])(
    'engine %s of an electric car', (cc, error) => expect(errors({ engine_cc: cc, battery_capacity_kwh: '50' }, true)).toEqual(error ? { engine_cc: error } : {}));
  it.each([['300', undefined], ['0.1', undefined], ['301', 'Ємність батареї не може перевищувати 300 кВт·год.'], ['0', 'Вкажіть ємність батареї (кВт·год).'], [' ', 'Вкажіть ємність батареї (кВт·год).'], ['-5', 'Вкажіть ємність батареї (кВт·год).'], ['abc', 'Вкажіть число цифрами, наприклад 12 500.']])(
    'battery %s', (kwh, error) => expect(errors({ battery_capacity_kwh: kwh }, true).battery_capacity_kwh).toBe(error));
  it.each([['1990', false], ['1989', true], ['2027', false], ['2028', true], ['abc', true]])('year %s', (year, wrong) =>
    expect(errors({ vehicle_year: year }).vehicle_year).toBe(wrong ? 'Рік випуску має бути від 1990 до 2027.' : undefined));
  it('own estimate of the repair', () => {
    const own = (low: string, high: string) => errors({ repair_choice: OWN_REPAIR, repair_min_usd: low, repair_max_usd: high });
    expect([own('0', '0'), own('100', '100'), own('100', '200')]).toEqual([{}, {}, {}]);
    expect(own(' ', ' ')).toEqual({ repair_min_usd: 'Вкажіть суму ремонту «від» ($).', repair_max_usd: 'Вкажіть суму ремонту «до» ($).' });
    expect(own('-1', '-1')).toEqual({ repair_min_usd: 'Вкажіть суму ремонту «від» ($).', repair_max_usd: 'Вкажіть суму ремонту «до» ($).' });
    expect(own('200', '100')).toEqual({ repair_max_usd: 'Сума «до» не може бути меншою за суму «від».' });
    expect(own('abc', '100')).toEqual({ repair_min_usd: 'Вкажіть число цифрами, наприклад 12 500.' });
    expect(own('1', 'abc')).toEqual({ repair_max_usd: 'Вкажіть число цифрами, наприклад 12 500.' });
    expect(errors({ repair_choice: '7', repair_min_usd: 'abc', repair_max_usd: '-1' })).toEqual({});
  });
});

describe('an error of the calculation', () => {
  const GENERIC = 'Не вдалося виконати розрахунок. Спробуйте пізніше.';
  it('fields of the form', () => {
    expect(describeCalcError(new ApiError(400, { engine_cc: ['Завеликий', 'x'], year: 'Старий', nested: [['Глибоко']], odd: { a: 1 }, none: [] }))).toEqual({
      fieldErrors: { engine_cc: 'Завеликий', year: 'Старий', nested: 'Глибоко' }, message: 'Перевірте поля форми.', details: [],
    });
  });
  it('rates that are not set are named in human words', () => {
    const view = describeCalcError(new ApiError(422, { missing: ['ExchangeRate: для USD', 'UsLandRoute', 'AuctionFeeTier copart', 'Щось інше', 5] }));
    expect(view).toMatchObject({ fieldErrors: {}, showContact: true, details: ['курс валют: USD', 'доставка по США', 'збір аукціону: copart', 'Щось інше'] });
    expect(view.message).toContain('Калькулятор ще не налаштовано');
    expect(describeCalcError(new ApiError(422, null)).details).toEqual([]);
    expect(describeCalcError(new ApiError(422, { missing: 'ExchangeRate' })).details).toEqual([]);
  });
  it('too many tries: no contact; a failure of the server: a contact', () => {
    expect(describeCalcError(new ApiError(429, {}))).toEqual({ fieldErrors: {}, message: 'Забагато розрахунків, спробуйте за годину.', details: [] });
    for (const err of [new ApiError(500, {}), new ApiError(400, null), new ApiError(400, 'text'), new Error('down'), null]) {
      expect(describeCalcError(err)).toEqual({ fieldErrors: {}, message: GENERIC, details: [], showContact: true });
    }
  });
});

it.each([['0.1000', '10'], ['0.0500', '5'], ['0.125', '12.5'], ['0.2', '20'], ['1', '100'], ['0.00333', '0.333'], ['0.1050', '10.5'], ['', '—'], [undefined, '—'], ['abc', '—'], ['0.1x', '—'], ['x0.1', '—'], ['12.5', '1250']])(
  'the rate %s in percent', (rate, shown) => expect(percentFromDecimal(rate)).toBe(shown));

it('a missing rate is named in words, without the name of the table', () => {
  const missing = ['AuctionFeeTier', 'UsLandRoute', 'OceanFreightRate', 'EuToUaDeliveryRate', 'ExchangeRate', 'CustomsExciseRate', 'CustomsCalcRule', 'PensionFundBracket'];
  const { details } = describeCalcError(new ApiError(422, { missing: missing.map((name) => `${name}:  для  X для Y`) }));
  for (const text of details) expect(text).toMatch(/^[а-яіїє][а-яіїєА-ЯІЇЄ →]+: X для Y$/);
  expect(new Set(details).size).toBe(missing.length);
});

it('a zero inside a rate is a part of it', () => expect(percentFromDecimal('0.12050')).toBe('12.05'));

describe('the auction fee choices', () => {
  const combo = (auction: string, member_type: string, payment_type: string, title_type: string) => ({ auction, member_type, payment_type, title_type });
  const options = {
    ...RATES.options,
    combinations: [
      combo('copart', 'basic', 'card', 'clean'), combo('copart', 'premium', 'wire', 'clean'),
      combo('copart', 'premium', 'wire', 'salvage'), combo('iaai', 'basic', 'card', 'clean'),
    ],
  };
  const tier = (f: CalcForm) => [f.auction, f.member_type, f.payment_type, f.title_type];

  it('only what exists with the choices before is offered', () => {
    const start = filled({ auction: 'copart', member_type: 'basic' });
    expect(tierValues(start, options, 'member_type')).toEqual(['basic', 'premium', 'premium']);
    expect(tierValues(start, options, 'payment_type')).toEqual(['card']);
    expect(tierValues(start, RATES.options, 'payment_type')).toBeNull();
  });
  it('an impossible choice moves to the default one, otherwise to the first that exists', () => {
    expect(tier(withTier(filled({ auction: 'copart', member_type: 'premium', payment_type: 'card', title_type: 'clean' }), options)))
      .toEqual(['copart', 'premium', 'wire', 'clean']);
    expect(tier(withTier(filled({ auction: 'iaai', member_type: 'premium', payment_type: 'wire', title_type: 'salvage' }), options)))
      .toEqual(['iaai', 'basic', 'card', 'clean']);
    expect(tier(withTier(filled({ auction: 'copart', member_type: 'premium', payment_type: 'wire', title_type: 'x' }), options)))
      .toEqual(['copart', 'premium', 'wire', 'salvage']);
  });
  it('a possible choice and a form without the list stay as they are', () => {
    const kept = filled({ auction: 'copart', member_type: 'premium', payment_type: 'wire', title_type: 'clean' });
    expect(withTier(kept, options)).toEqual(kept);
    expect(withTier(kept, RATES.options)).toBe(kept);
  });
  it('the form of a link starts from an existing set', () => {
    expect(tier(form('auction=iaai&title_type=salvage', { ...RATES, options }))).toEqual(['iaai', 'basic', 'card', 'clean']);
  });
});
