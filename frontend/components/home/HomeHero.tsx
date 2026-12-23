'use client';
import type { ReactNode } from 'react';
import { FIELD_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Label } from '@/components/shadcn/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/shadcn/tabs';
import { HERO_LABELS as L } from '@/lib/labels';
import { sendMetric } from '@/lib/metrics';
import type { CalcOption } from '@/lib/types';

const SUBMIT = 'w-full bg-accent px-6 text-base text-accent-foreground hover:bg-accent/85 sm:w-auto';

interface Props {
  /** The local catalog tab exists only while C2C is on. */
  c2c: boolean;
  /** Fuel types of the calculator; empty (API down) = no fuel field. */
  fuelTypes: CalcOption[];
  /** Lines under the forms. */
  children?: ReactNode;
}

/**
 * Both forms are plain GET forms: the browser validates them and builds the query that
 * /calculator and /ua already read, so no client-side URL code is needed (13.16).
 */
function ImportForm({ fuelTypes }: { fuelTypes: CalcOption[] }) {
  return (
    <form action="/calculator" method="get" data-testid="hero-import-form"
      onSubmit={() => sendMetric('home_cta_hero')} className="grid gap-3 sm:grid-cols-3">
      <div>
        <Label htmlFor="hero-price" className="mb-1.5">{L.price}</Label>
        <Input id="hero-price" name="auction_price_usd" type="number" inputMode="decimal" min={1} max={1_000_000} step="0.01" required />
      </div>
      {fuelTypes.length > 0 && (
        <div>
          <Label htmlFor="hero-fuel" className="mb-1.5">{L.fuel}</Label>
          <select id="hero-fuel" name="fuel_type" className={FIELD_CLASS}>
            {fuelTypes.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </div>
      )}
      <div>
        <Label htmlFor="hero-engine" className="mb-1.5">{L.engine}</Label>
        <Input id="hero-engine" name="engine_cc" type="number" inputMode="numeric" min={1} max={10000} />
      </div>
      <div className="sm:col-span-3">
        <Button type="submit" size="lg" className={SUBMIT}>{L.calculate}</Button>
      </div>
    </form>
  );
}

function CatalogForm() {
  return (
    <form action="/ua" method="get" data-testid="hero-catalog-form"
      onSubmit={() => sendMetric('home_cta_hero')} className="grid gap-3 sm:grid-cols-2">
      <div>
        <Label htmlFor="hero-make" className="mb-1.5">{L.make}</Label>
        <Input id="hero-make" name="make" maxLength={50} />
      </div>
      <div>
        <Label htmlFor="hero-price-max" className="mb-1.5">{L.priceMax}</Label>
        <Input id="hero-price-max" name="price_max" type="number" inputMode="numeric" min={1} />
      </div>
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
        Повна вартість авто з аукціонів Copart та IAAI ще до ставки: викуп, доставка морем і розмитнення в одному розрахунку.
      </p>
      <div className="mt-8 max-w-xl">
        {c2c ? (
          <Tabs defaultValue="import">
            <TabsList>
              <TabsTrigger value="import">{L.importTab}</TabsTrigger>
              <TabsTrigger value="catalog">{L.catalogTab}</TabsTrigger>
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
