/**
 * E2E (9.52): reference examples of the calculator through /calculator.
 * The examples are shared with pricing/tests_reference_examples.py, which checks every line with the test rates of
 * that file. The e2e stack has its own seeded rates (e2e_seed), so here the screen is compared with the API answer of
 * the same calculation, and with the reference only for what depends on rates that are the same in both: the excise in EUR.
 */
import fs from 'fs';
import path from 'path';
import { formatUah, formatUsd } from '../lib/format';
import type { CalcResult } from '../lib/types';
import { test, expect } from './fixtures';

test.use({ storageState: { cookies: [], origins: [] } });

type Example = {
  name: string;
  inputs: {
    fuel_type: string;
    auction_price_usd: string;
    engine_cc: number;
    vehicle_year: number;
    battery_capacity_kwh?: string;
  };
  expected: { excise_eur: string };
};
type Reference = {
  calculation_date: string;
  rates: { excise: { fuel_type: string; engine_cc_min: number; engine_cc_max: number | null;
    eur_per_100cc: string; ev_excise_eur_per_kwh: string | null }[] };
  examples: Example[];
};

const reference: Reference = JSON.parse(
  fs.readFileSync(path.join(__dirname, '..', '..', 'pricing', 'data', 'reference_examples.json'), 'utf-8'),
);

/** Engine volumes the form offers, and excise rates that e2e_seed has too. */
const THROUGH_UI = ['petrol_2000_age_5', 'diesel_3500_new_car_age_floor', 'electric_75_5_kwh'];

const kyivYear = () => Number(new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Kyiv', year: 'numeric' }).format(new Date()));

function exciseRate({ inputs }: Example): number {
  const row = reference.rates.excise.find((r) => r.fuel_type === inputs.fuel_type && r.engine_cc_min <= inputs.engine_cc
    && (r.engine_cc_max === null || r.engine_cc_max >= inputs.engine_cc))!;
  return Number(inputs.fuel_type === 'electric' ? row.ev_excise_eur_per_kwh : row.eur_per_100cc);
}

for (const name of THROUGH_UI) {
  test(`reference ${name}: the screen repeats the API breakdown`, async ({ calculatorPage }) => {
    const example = reference.examples.find((e) => e.name === name)!;
    const { inputs } = example;
    const isElectric = inputs.fuel_type === 'electric';
    // The age of the car is kept: the site calculates on today's date, the reference on its own.
    const age = Number(reference.calculation_date.slice(0, 4)) - inputs.vehicle_year;

    await calculatorPage.goto();
    await calculatorPage.fuel.selectOption(inputs.fuel_type);
    if (isElectric) await calculatorPage.battery.fill(inputs.battery_capacity_kwh!);
    else await calculatorPage.engineCc.selectOption(String(inputs.engine_cc));
    await calculatorPage.price.fill(inputs.auction_price_usd);
    await calculatorPage.year.fill(String(kyivYear() - age));
    const response = await calculatorPage.calculate();
    expect(response.status()).toBe(201);
    const { breakdown: b, applied_rates: rates }: CalcResult = await response.json();

    // Fails when the seeded rate moves away from the reference one: then the sum below no longer means anything.
    expect(Number(isElectric ? rates.ev_excise_eur_per_kwh : rates.excise_eur_per_100cc)).toBe(exciseRate(example));
    expect(Number(b.excise_eur)).toBe(Number(example.expected.excise_eur));

    const usd = (value: string) => formatUsd(value);
    const uah = (value: string) => formatUah(value);
    const lines: [RegExp, string, string][] = [
      [/^Ціна аукціону/, usd(b.auction_price_usd), '—'],
      [/^Аукціонний збір/, usd(b.auction_fee_usd), '—'],
      [/^Логістика США/, usd(b.us_land_usd), '—'],
      [/^Морський фрахт/, usd(b.ocean_freight_usd), '—'],
      [/^Доставка ЄС/, usd(b.eu_to_ua_usd), '—'],
      [/^Акциз \(/, '—', uah(b.excise_uah)],
      [/^Мито \d/, usd(b.duty_usd), uah(b.duty_uah)],
      [/^ПДВ \d/, '—', uah(b.vat_uah)],
      [/^Пенсійний збір \d/, '—', uah(b.pension_fund_uah)],
      ...(b.broker_services ?? []).map((s): [RegExp, string, string] => [
        new RegExp(`^${s.title.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`), usd(s.amount_usd), '—']),
      [/^Разом/, usd(b.total_usd_full!), uah(b.total_uah)],
    ];
    for (const [label, inUsd, inUah] of lines) {
      const row = calculatorPage.result.getByRole('row', { name: label });
      await expect(row.getByRole('cell')).toHaveText([label, inUsd, inUah]);
    }
    await expect(calculatorPage.result.getByRole('row', { name: /^Акциз \(/ })).toContainText(`(${b.excise_eur} EUR)`);
  });
}
