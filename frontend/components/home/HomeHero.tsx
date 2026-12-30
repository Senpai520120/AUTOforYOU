'use client';
import { useState, type FormEvent, type ReactNode } from 'react';
import { FIELD_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import EngineVolumeSelect from '@/components/forms/EngineVolumeSelect';
import { otherSpelling, useMakes } from '@/components/local/MakeModelSelect';
import { POPULAR_MAKES, POPULAR_MAKES_FIRST } from '@/lib/popular-makes';
import { Label } from '@/components/shadcn/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/shadcn/tabs';
import { HERO_LABELS as L } from '@/lib/labels';
import { sendMetric } from '@/lib/metrics';
import type { FuelOption } from '@/lib/types';
import NumberInput from '@/components/forms/NumberInput';
import FieldError from '@/components/ui/FieldError';
import { focusFirstInvalid } from '@/lib/form-errors';

const SUBMIT = 'w-full bg-accent px-6 text-base text-accent-foreground hover:bg-accent/85 sm:w-auto';

interface Props {
  /** The local catalog tab exists only while C2C is on. */
  c2c: boolean;
  /** Fuel types of the calculator; empty (API down) = no fuel field. */
  fuelTypes: FuelOption[];
  /** Lines under the forms. */
  children?: ReactNode;
}

/**
 * Both forms are plain GET forms: they build the query that /calculator and /ua already read,
 * so no client-side URL code is needed (13.16).
 */

/** Messages of the empty fields, the same words as on /calculator. Native bubbles speak the browser's language. */
const REQUIRED: Record<string, string> = {
  'hero-price': 'Вкажіть ціну аукціону ($).',
  'hero-engine': "Оберіть об'єм двигуна.",
  'hero-year': 'Вкажіть рік випуску.',
};

function ImportForm({ fuelTypes }: { fuelTypes: FuelOption[] }) {
  const [fuel, setFuel] = useState(fuelTypes[0]?.value ?? '');
  // An electric car has no engine volume; without the list of fuels the calculator asks itself.
  const needsVolume = fuelTypes.some(o => o.value === fuel && !o.requires_battery);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const invalid = (id: string) => ({
    'aria-invalid': !!errors[id], 'aria-describedby': errors[id] ? `err-${id}` : undefined,
  });

  const submit = (e: FormEvent<HTMLFormElement>) => {
    const form = e.currentTarget;
    const problems: Record<string, string> = {};
    for (const id of Object.keys(REQUIRED)) {
      const field = form.querySelector<HTMLInputElement | HTMLSelectElement>(`#${id}`);
      // A wrong number carries its own Ukrainian message (NumberInput).
      if (field && !field.validity.valid) problems[id] = field.value ? field.validationMessage : REQUIRED[id];
    }
    setErrors(problems);
    if (Object.keys(problems).length === 0) return sendMetric('home_cta_hero');
    e.preventDefault();
    // aria-invalid appears with the next render.
    requestAnimationFrame(() => focusFirstInvalid(form));
  };

  return (
    <form action="/calculator" method="get" data-testid="hero-import-form" noValidate onSubmit={submit}
      onChange={e => {
        const { id } = e.target as Element;
        setErrors(current => ({ ...current, [id]: '' }));
      }}
      className="grid gap-3 sm:grid-cols-2">
      <div>
        <Label htmlFor="hero-price" className="mb-1.5">{L.price}</Label>
        <NumberInput id="hero-price" name="auction_price_usd" min={1} max={1_000_000} required {...invalid('hero-price')} />
        <FieldError id="err-hero-price" text={errors['hero-price']} />
      </div>
      {fuelTypes.length > 0 && (
        <div>
          <Label htmlFor="hero-fuel" className="mb-1.5">{L.fuel}</Label>
          <select id="hero-fuel" name="fuel_type" className={FIELD_CLASS} value={fuel}
            onChange={e => setFuel(e.target.value)}>
            {fuelTypes.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
      )}
      <div>
        <Label htmlFor="hero-engine" className="mb-1.5">{L.engine}</Label>
        <EngineVolumeSelect id="hero-engine" name="engine_cc" defaultValue="" required={needsVolume}
          {...invalid('hero-engine')} />
        <FieldError id="err-hero-engine" text={errors['hero-engine']} />
      </div>
      <div>
        <Label htmlFor="hero-year" className="mb-1.5">{L.year}</Label>
        <NumberInput id="hero-year" name="vehicle_year" integer min={1990} max={new Date().getFullYear() + 1} required
          {...invalid('hero-year')} />
        <FieldError id="err-hero-year" text={errors['hero-year']} />
      </div>
      <div className="sm:col-span-2">
        <Button type="submit" size="lg" className={SUBMIT}>{L.calculate}</Button>
      </div>
      {/* The calculator opens with the result at once. */}
      <input type="hidden" name="show" value="1" />
    </form>
  );
}

/** Popular makes as buttons that fill the field; «Показати ще» opens the rest below. */
function MakeChips({ names, value, onPick }: { names: string[]; value: string; onPick: (name: string) => void }) {
  const [all, setAll] = useState(false);
  const shown = all ? names : names.slice(0, POPULAR_MAKES_FIRST);
  if (names.length === 0) return null;
  return (
    <div role="group" aria-label="Популярні марки" className="flex flex-wrap gap-2 sm:col-span-2">
      {shown.map(name => (
        <Button key={name} type="button" variant={name === value ? 'default' : 'outline'} aria-pressed={name === value}
          onClick={() => onPick(name === value ? '' : name)}>{name}</Button>
      ))}
      {!all && names.length > POPULAR_MAKES_FIRST && (
        <Button type="button" variant="ghost" onClick={() => setAll(true)}>{L.moreMakes}</Button>
      )}
    </div>
  );
}

function CatalogForm() {
  const { makes } = useMakes();
  const [make, setMake] = useState('');
  const known = new Set(makes?.map(m => m.name));
  return (
    <form action="/ua" method="get" data-testid="hero-catalog-form"
      onSubmit={() => sendMetric('home_cta_hero')} className="grid gap-3 sm:grid-cols-2">
      <div>
        <Label htmlFor="hero-make" className="mb-1.5">{L.make}</Label>
        <Input id="hero-make" name="make" maxLength={50} list="hero-make-options" autoComplete="off"
          value={make} onChange={e => setMake(e.target.value)} />
        <datalist id="hero-make-options">
          {makes?.map(m => <option key={m.id} value={m.name}>{otherSpelling(m, make)}</option>)}
        </datalist>
      </div>
      <div>
        <Label htmlFor="hero-price-max" className="mb-1.5">{L.priceMax}</Label>
        <NumberInput id="hero-price-max" name="price_max" integer min={1} />
      </div>
      <MakeChips names={POPULAR_MAKES.filter(name => known.has(name))} value={make} onPick={setMake} />
      <div className="sm:col-span-2">
        <Button type="submit" size="lg" className={SUBMIT}>{L.find}</Button>
      </div>
    </form>
  );
}

export default function HomeHero({ c2c, fuelTypes, children }: Props) {
  return (
    <div>
      <h1 className="max-w-[16ch] text-4xl font-medium leading-[1.05] tracking-[-0.02em] text-foreground md:text-6xl md:tracking-[-0.03em]">
        Пригон авто з США під ключ в Україну
      </h1>
      <p className="mt-6 max-w-[36rem] text-lg text-muted-foreground">
        Орієнтовна вартість авто з аукціонів Copart та IAAI ще до ставки: збір аукціону, доставка морем і розмитнення в одному розрахунку.
      </p>
      <div className="mt-8 max-w-xl">
        {c2c ? (
          <Tabs defaultValue="import">
            <TabsList>
              <TabsTrigger value="import" className="min-h-11">{L.importTab}</TabsTrigger>
              <TabsTrigger value="catalog" className="min-h-11">{L.catalogTab}</TabsTrigger>
            </TabsList>
            <TabsContent value="import" className="mt-2"><ImportForm fuelTypes={fuelTypes} /></TabsContent>
            <TabsContent value="catalog" className="mt-2"><CatalogForm /></TabsContent>
          </Tabs>
        ) : (
          <ImportForm fuelTypes={fuelTypes} />
        )}
      </div>
      {children}
    </div>
  );
}
