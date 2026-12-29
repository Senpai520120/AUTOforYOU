'use client';
import { trackEvent } from '@/lib/analytics';
import { Suspense, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { useCalcOptions } from '@/lib/use-calc-options';
import { useHydrated } from '@/lib/use-hydrated';
import { pricingApi, CalcInputs } from '@/api/pricing';
import { CalcOption, CalcRatesResponse, CalcResult } from '@/lib/types';
import { CalcErrorView, describeCalcError } from '@/lib/calc-errors';
import { trackCalculatorVisitOnce } from '@/lib/metrics';
import CalcBreakdown from '@/components/calculator/CalcBreakdown';
import PartnerVinLink from '@/components/calculator/PartnerVinLink';
import CalculatorFaq from '@/components/content/CalculatorFaq';
import CalculatorHowWeCount from '@/components/calculator/CalculatorHowWeCount';
import DemoBanner from '@/components/ui/DemoBanner';
import Spinner from '@/components/ui/Spinner';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Label } from '@/components/shadcn/label';
import { Skeleton } from '@/components/shadcn/skeleton';
import { CircleAlert } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';
import FallbackContact, { useFallbackSettings } from '@/components/ui/FallbackContact';
import NumberInput from '@/components/forms/NumberInput';
import EngineVolumeSelect from '@/components/forms/EngineVolumeSelect';
import { type CalcForm, maxYear, OWN_REPAIR, HYBRID_FUELS, HYBRID_ENGINES, initialForm, tierValues, toInputs, validateForm, withLocation, withTier, withUsPort, type TierKey } from '@/lib/calc-form';

/** Keys of the page's own query, besides the inputs; `year` is what old links call `vehicle_year`. */
const QUERY_KEYS = ['year', 'show', 'ua_delivery_rate', 'us_state', 'repair_rate', 'repair_min_usd', 'repair_max_usd',
  'battery_capacity_kwh'];

/** The inputs of a shown result in the address, so that reload and «back» keep them. Foreign parameters stay. */
function keepInUrl(inputs: CalcInputs) {
  const url = new URL(window.location.href);
  for (const key of [...QUERY_KEYS, ...Object.keys(inputs)]) url.searchParams.delete(key);
  for (const [key, value] of Object.entries(inputs)) {
    if (value !== undefined && value !== '') url.searchParams.set(key, String(value));
  }
  url.searchParams.set('show', '1');
  window.history.replaceState(null, '', url);
}

const FIELD_ORDER = ['auction_price_usd', 'engine_cc', 'battery_capacity_kwh', 'vehicle_year', 'repair_min_usd', 'repair_max_usd'];

function focusFirstErrorField(errors: Record<string, string>) {
  const first = FIELD_ORDER.find(name => errors[name]) ?? Object.keys(errors)[0];
  if (first) document.getElementById(first)?.focus();
}

// Native <select>: e2e and mobile browsers work with it better than with the Radix list; look — like shadcn
// Input.
const selectCls = 'min-h-11 w-full rounded-md border border-input bg-card px-3 py-2 text-base md:text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring aria-invalid:border-destructive';
const labelCls = 'mb-1.5 text-sm font-medium text-foreground';
const hintCls = 'text-xs text-muted-foreground mt-1.5';

function FieldError({ name, errors }: { name: string; errors: Record<string, string> }) {
  if (!errors[name]) return null;
  return <p id={`err-${name}`} role="alert" className="mt-1.5 flex items-start gap-1 text-xs font-medium text-destructive" data-testid={`error-${name}`}><CircleAlert className="mt-px size-3.5 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />{errors[name]}</p>;
}

function Select({ id, label, value, options, onChange, errors, disabledValues = [] }: {
  id: keyof CalcForm; label: string; value: string; options: CalcOption[];
  onChange: (v: string) => void; errors: Record<string, string>; disabledValues?: string[];
}) {
  return (
    <div>
      <Label htmlFor={id} className={labelCls}>{label}</Label>
      <select id={id} name={id} aria-invalid={!!errors[id]} aria-describedby={errors[id] ? `err-${id}` : undefined} className={selectCls} value={value} onChange={e => onChange(e.target.value)}>
        {options.map(o => (
          <option key={o.value} value={o.value} disabled={disabledValues.includes(o.value)}>{o.label}</option>
        ))}
      </select>
      <FieldError name={id} errors={errors} />
    </div>
  );
}

function CalculatorForm({ data }: { data: CalcRatesResponse }) {
  const params = useSearchParams();
  const o = data.options;
  const [chosen, setForm] = useState<CalcForm>(() => initialForm(data, params));
  // The reference data may be replaced under a filled form: the fee set is kept possible.
  const form = withTier(chosen, o);
  // Until the script runs the fields are closed: a value typed then would be lost, a click would send the form itself.
  const hydrated = useHydrated();
  const [result, setResult] = useState<CalcResult | null>(null);
  const [calculated, setCalculated] = useState<CalcInputs>();
  const [loading, setLoading] = useState(false);
  const resultRef = useRef<HTMLDivElement>(null);
  // Move focus to the result so keyboard and screen-reader users land on it.
  useEffect(() => {
    if (!result) return;
    const el = resultRef.current;
    if (!el) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    el.focus({ preventScroll: true });
    el.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  }, [result]);
  const [error, setError] = useState<CalcErrorView | null>(null);
  const [clientErrors, setClientErrors] = useState<Record<string, string>>({});
  const showContact = !!error?.showContact;
  const contactSettings = useFallbackSettings(showContact);
  const listingParam = Number(params.get('listing'));
  const listingId = Number.isInteger(listingParam) && listingParam > 0 ? listingParam : undefined;

  const set = (key: keyof CalcForm, val: string) => {
    setForm(f => ({ ...f, [key]: val }));
    setClientErrors(prev => {
      const next = { ...prev };
      delete next[key];
      return next;
    });
  };
  const requiresBattery = !!o.fuel_types.find(f => f.value === form.fuel_type)?.requires_battery;
  const reachableEu = o.us_ports.find(p => p.value === form.us_port)?.eu_ports ?? [];
  const state = o.us_states?.find(s => s.value === form.us_state);
  const region = o.auction_locations.find(l => l.value === (state ? state.region : form.auction_location));
  const noStateTariff = !!state && !state.region;
  const reachableUs = region?.us_ports ?? [];
  const stateOptions: CalcOption[] = [{ value: '', label: 'Не знаю штат — оберу локацію' }, ...(o.us_states ?? [])];
  const fieldErrors = Object.keys(clientErrors).length ? clientErrors : (error?.fieldErrors ?? {});

  // The city is available if the rate exists from any EU port or from the selected one.
  const cities = data.ua_delivery_rates.filter(c => !c.eu_port || c.eu_port === form.eu_port);
  const cityOptions: CalcOption[] = [
    { value: '', label: 'Не обрано — уточнити в менеджера' },
    ...cities.map(c => ({ value: String(c.id), label: c.quote_on_request ? `${c.destination} (ціна за запитом)` : c.destination })),
  ];
  const cityValue = cities.some(c => String(c.id) === form.ua_delivery_rate) ? form.ua_delivery_rate : '';

  const repairRanges = data.repair_cost_ranges ?? [];
  const repairOptions: CalcOption[] = [
    { value: '', label: 'Не враховувати' },
    ...repairRanges.map(r => ({ value: String(r.id), label: r.damage_type })),
    { value: OWN_REPAIR, label: 'Власна оцінка' },
  ];

  // Choices without an auction fee are not offered.
  const noTier = (key: TierKey, options: CalcOption[]) => {
    const values = tierValues(form, o, key);
    return values ? options.map(option => option.value).filter(value => !values.includes(value)) : [];
  };

  const changeUsPort = (value: string) => setForm(f => withUsPort(f, o, value));
  const changeLocation = (value: string) => {
    set('auction_location', value);
    setForm(f => withLocation(f, o, value));
  };

  // The state picks the region.
  const changeState = (value: string) => {
    set('us_state', value);
    const next = o.us_states?.find(s => s.value === value)?.region;
    if (next) changeLocation(next);
  };

  // A shared link (10.14) shows the result at once, once.
  const formRef = useRef<HTMLFormElement>(null);
  const autoShown = useRef(false);
  useEffect(() => {
    if (autoShown.current || params.get('show') !== '1') return;
    autoShown.current = true;
    formRef.current?.requestSubmit();
  }, [params]);

  const calculate = async (e: React.FormEvent) => {
    e.preventDefault();
    // The shown result stays until the new one comes: a lead being filled in under it must not be lost.
    setError(null);
    // The address gets show=1 below, which must not start a second calculation.
    autoShown.current = true;
    if (noStateTariff) return;  // the message under the state select explains why
    const problems = validateForm(form, requiresBattery);
    setClientErrors(problems);
    if (Object.keys(problems).length) {
      focusFirstErrorField(problems);
      return;
    }
    setLoading(true);
    try {
      const inputs = toInputs({ ...form, ua_delivery_rate: cityValue }, requiresBattery);
      setResult(await pricingApi.calculate(inputs));
      setCalculated(inputs);
      keepInUrl(inputs);
      trackEvent('calculator_calculate', { source: 'calculator' });
    } catch (err: unknown) {
      const view = describeCalcError(err);
      setError(view);
      if (Object.keys(view.fieldErrors).length) setTimeout(() => focusFirstErrorField(view.fieldErrors), 0);
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <DemoBanner show={data.is_demo} title={data.demo_banner.title} text={data.demo_banner.text} />
      <form ref={formRef} onSubmit={calculate} noValidate aria-busy={loading} className="bg-card text-card-foreground border border-border rounded-xl shadow-sm p-6 md:p-8 mt-6">
        <fieldset disabled={!hydrated} className="min-w-0 space-y-6">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <Label htmlFor="auction_price_usd" className={labelCls}>Ціна аукціону ($)</Label>
            <NumberInput id="auction_price_usd" name="auction_price_usd" aria-invalid={!!fieldErrors.auction_price_usd} aria-describedby={fieldErrors.auction_price_usd ? "err-auction_price_usd" : undefined} required min={0}
              placeholder="Наприклад, 8500"
              value={form.auction_price_usd} onValueChange={v => set('auction_price_usd', v)} />
            <p className={hintCls}>Вкажіть ставку на аукціоні в USD.</p>
            <FieldError name="auction_price_usd" errors={fieldErrors} />
          </div>
          <div>
            <Label htmlFor="engine_cc" className={labelCls}>Об&apos;єм двигуна, л</Label>
            <EngineVolumeSelect id="engine_cc" name="engine_cc" className={selectCls} aria-invalid={!!fieldErrors.engine_cc} aria-describedby={fieldErrors.engine_cc ? "err-engine_cc" : undefined} required={!requiresBattery}
              value={form.engine_cc} onChange={e => set('engine_cc', e.target.value)} />
            <FieldError name="engine_cc" errors={fieldErrors} />
          </div>
          <Select id="fuel_type" label="Тип палива" value={form.fuel_type} options={o.fuel_types}
            onChange={v => set('fuel_type', v)} errors={fieldErrors} />
          {HYBRID_FUELS.includes(form.fuel_type) && (
            <Select id="hybrid_engine" label="Двигун гібрида" value={form.hybrid_engine} options={HYBRID_ENGINES}
              onChange={v => set('hybrid_engine', v)} errors={fieldErrors} />
          )}
          {requiresBattery && (
            <div>
              <Label htmlFor="battery_capacity_kwh" className={labelCls}>Ємність батареї (кВт·год)</Label>
              <NumberInput id="battery_capacity_kwh" name="battery_capacity_kwh" aria-invalid={!!fieldErrors.battery_capacity_kwh} aria-describedby={fieldErrors.battery_capacity_kwh ? "err-battery_capacity_kwh" : undefined} required min={1} max={300}
               
                value={form.battery_capacity_kwh} onValueChange={v => set('battery_capacity_kwh', v)} />
              <p className={hintCls}>Акциз електромобіля рахується від ємності батареї.</p>
              <FieldError name="battery_capacity_kwh" errors={fieldErrors} />
            </div>
          )}
          <div>
            <Label htmlFor="vehicle_year" className={labelCls}>Рік випуску</Label>
            <Input id="vehicle_year" name="vehicle_year" aria-invalid={!!fieldErrors.vehicle_year} aria-describedby={fieldErrors.vehicle_year ? "err-vehicle_year" : undefined} type="number" required min={1990} max={maxYear()}
              placeholder="Наприклад, 2019"
              value={form.vehicle_year} onChange={e => set('vehicle_year', e.target.value)} />
            <FieldError name="vehicle_year" errors={fieldErrors} />
          </div>
          <Select id="auction" label="Аукціон" value={form.auction} options={o.auctions}
            onChange={v => set('auction', v)} errors={fieldErrors} disabledValues={noTier('auction', o.auctions)} />
          {o.us_states && (
            <div>
              <Select id="us_state" label="Штат майданчика" value={form.us_state} options={stateOptions}
                onChange={changeState} errors={fieldErrors} />
              {noStateTariff && (
                <p role="alert" className="mt-1.5 text-xs font-medium text-destructive" data-testid="us-state-no-tariff">
                  Для цього штату ще немає тарифу доставки по США — вартість підрахує менеджер.
                </p>
              )}
              {region && state && (
                <p className={hintCls} data-testid="us-state-region">
                  Регіон: {region.label}. Тариф доставки є до портів:{' '}
                  {o.us_ports.filter(p => region.us_ports.includes(p.value)).map(p => p.label).join(', ')}.
                </p>
              )}
            </div>
          )}
          {!state && (
            <Select id="auction_location" label="Локація аукціону" value={form.auction_location} options={o.auction_locations}
              onChange={changeLocation} errors={fieldErrors} />
          )}
          <Select id="us_port" label="Порт США" value={form.us_port} options={o.us_ports} onChange={changeUsPort}
            errors={fieldErrors} disabledValues={o.us_ports.map(p => p.value).filter(p => !reachableUs.includes(p))} />
          <Select id="eu_port" label="Порт ЄС" value={form.eu_port} options={o.eu_ports} onChange={v => set('eu_port', v)}
            errors={fieldErrors} disabledValues={o.eu_ports.map(p => p.value).filter(p => !reachableEu.includes(p))} />
          <Select id="ua_delivery_rate" label="Доставка по Україні (місто)" value={cityValue} options={cityOptions}
            onChange={v => set('ua_delivery_rate', v)} errors={fieldErrors} />
          <div>
            <Select id="repair_choice" label={repairRanges.length ? 'Ремонт: тип пошкодження' : 'Ремонт'}
              value={form.repair_choice} options={repairOptions}
              onChange={v => set('repair_choice', v)} errors={{ repair_choice: fieldErrors.repair_rate }} />
            <p className={hintCls}>Показуємо окремо, у суму «під ключ» не входить.</p>
          </div>
          {form.repair_choice === OWN_REPAIR && ([['repair_min_usd', 'Ремонт від ($)'], ['repair_max_usd', 'Ремонт до ($)']] as const)
            .map(([id, label]) => (
              <div key={id}>
                <Label htmlFor={id} className={labelCls}>{label}</Label>
                <NumberInput id={id} name={id} required min={0} aria-invalid={!!fieldErrors[id]}
                  aria-describedby={fieldErrors[id] ? `err-${id}` : undefined}
                  value={form[id]} onValueChange={v => set(id, v)} />
                <FieldError name={id} errors={fieldErrors} />
              </div>
            ))}
        </div>

        {/* 09-C5: auction tariff parameters — visible, so the user sees which values the fee is calculated with */}
        <details className="text-sm">
          <summary className="cursor-pointer py-3 font-medium text-muted-foreground hover:text-foreground">Параметри збору аукціону</summary>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mt-3">
            <Select id="member_type" label="Тип учасника" value={form.member_type ?? ''} options={o.member_types}
              onChange={v => set('member_type', v)} errors={fieldErrors} disabledValues={noTier('member_type', o.member_types)} />
            <Select id="payment_type" label="Тип оплати" value={form.payment_type ?? ''} options={o.payment_types}
              onChange={v => set('payment_type', v)} errors={fieldErrors} disabledValues={noTier('payment_type', o.payment_types)} />
            <Select id="title_type" label="Тип титулу" value={form.title_type ?? ''} options={o.title_types}
              onChange={v => set('title_type', v)} errors={fieldErrors} disabledValues={noTier('title_type', o.title_types)} />
          </div>
        </details>

        <Button type="submit" size="lg" disabled={loading} className="w-full text-base font-medium">
          {loading ? 'Розраховую...' : 'Розрахувати'}
        </Button>

        {error && (
          <div role="alert" data-testid="calc-error" className="text-destructive text-sm bg-destructive/10 border border-destructive/30 rounded-md p-3">
            <p>{error.message}</p>
            {error.details.length > 0 && (
              <ul className="list-disc ml-5 mt-1 text-xs">{error.details.map(d => <li key={d}>{d}</li>)}</ul>
            )}
            {showContact && <FallbackContact settings={contactSettings} />}
          </div>
        )}
        </fieldset>
      </form>

      {loading && <div className="flex justify-center mt-8"><Spinner size="lg" /></div>}
      {result && (
        <div ref={resultRef} tabIndex={-1} className="focus:outline-none">
          <CalcBreakdown result={result} listingId={listingId} vehicle={calculated}
            generalRoute={!calculated?.us_state && calculated?.auction_location === o.defaults.auction_location}
            onNewCalculation={() => { setResult(null); window.scrollTo({ top: 0 }); }} />
        </div>
      )}
    </>
  );
}

function FormSkeleton() {
  return (
    <div className="bg-card border border-border rounded-xl shadow-sm p-6 md:p-8 mt-6 grid grid-cols-1 sm:grid-cols-2 gap-4" data-testid="calc-skeleton" aria-busy="true">
      {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-14 rounded-md bg-muted" />)}
    </div>
  );
}

function CalculatorLoader({ initial }: { initial: CalcRatesResponse | null }) {
  const { data, failed, retrying, retry } = useCalcOptions(initial);

  const notConfigured = !!data && !data.options.is_configured;
  const settings = useFallbackSettings(failed || notConfigured);
  if (failed) {
    return (
      <div role="alert" data-testid="calc-load-failed" className="mt-6 text-sm text-destructive bg-destructive/10 border border-destructive/30 rounded-md p-4">
        <p>Не вдалося завантажити калькулятор.</p>
        <FallbackContact settings={settings} onRetry={retry} retrying={retrying} />
      </div>
    );
  }
  if (!data) return <FormSkeleton />;
  if (!data.options.is_configured) {
    return (
      <div data-testid="calc-not-configured" className="mt-6 text-sm text-card-foreground bg-muted border border-border rounded-md p-4">
        <p>Калькулятор ще не налаштовано. Розрахунок можна отримати в менеджера.</p>
        <FallbackContact settings={settings} onRetry={retry} retrying={retrying} />
      </div>
    );
  }
  return <CalculatorForm data={data} />;
}

export default function CalculatorView({ initial }: { initial: CalcRatesResponse | null }) {
  useEffect(() => { trackCalculatorVisitOnce(); }, []);
  return (
    <div className="max-w-3xl mx-auto">
      <h1 className="text-balance text-2xl md:text-3xl font-medium text-foreground mb-2">Калькулятор вартості «під ключ»</h1>
      <Suspense fallback={<FormSkeleton />}>
        <CalculatorLoader initial={initial} />
      </Suspense>
      <PartnerVinLink />
      <CalculatorHowWeCount />
      <CalculatorFaq />
    </div>
  );
}
