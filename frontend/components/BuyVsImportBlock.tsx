'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { localApi } from '@/api/local';
import LeadForm from '@/components/leads/LeadForm';
import { Button } from '@/components/shadcn/button';
import { Card } from '@/components/shadcn/card';
import { formatNoteDate } from '@/components/ui/CalcNotes';
import { budgetFrom, formatNumber, formatUah, formatUsd } from '@/lib/format';
import type { ImportEstimateResponse, LocalListing } from '@/lib/types';

/** Neutral wording: which one costs less, without promising a saving. */
function differenceText(difference: string): string {
  const usd = Math.round(Number(difference));
  if (usd === 0) return 'Орієнтовна вартість пригону приблизно дорівнює ціні оголошення.';
  const side = usd > 0 ? 'нижча' : 'вища';
  return `Орієнтовна вартість пригону ${side} за ціну оголошення на ${formatUsd(Math.abs(usd), 0)}.`;
}

/** «Buy this one or import a similar one» (4.12). Every figure comes from the API; without one only the request is offered. */
export default function BuyVsImportBlock({ listing }: { listing: LocalListing }) {
  const [data, setData] = useState<ImportEstimateResponse | null>(null);
  const [formOpen, setFormOpen] = useState(false);

  useEffect(() => {
    let cancelled = false;
    localApi.importEstimate(listing.id)
      .then(r => { if (!cancelled) setData(r); })
      // The limit or a failure of the estimate must not take the request form away.
      .catch(() => { if (!cancelled) setData({ estimate: null, reason: null }); });
    return () => { cancelled = true; };
  }, [listing.id]);

  const estimate = data?.estimate ?? null;
  const calculation = estimate?.calculation_id && estimate.calculation_token
    ? { calculation_id: estimate.calculation_id, calculation_token: estimate.calculation_token }
    : undefined;
  const car = `${listing.make} ${listing.model} ${listing.year}`;
  return (
    <section className="mt-8" aria-labelledby="buy-vs-import-title" aria-busy={data === null} data-testid="buy-vs-import">
      <h2 id="buy-vs-import-title" className="mb-3 text-lg font-medium text-foreground">
        {listing.import_origin === 'usa' ? 'Пригнати такий же' : 'Купити готове чи пригнати схоже'}
      </h2>
      <Card className="gap-0 p-4 shadow-none">
        <dl className="grid gap-4 sm:grid-cols-2">
          <div>
            <dt className="text-sm text-muted-foreground">Купити готове</dt>
            <dd className="mt-1 text-2xl font-medium tabular-nums text-foreground">
              {formatNumber(listing.price)} {listing.currency}
            </dd>
          </div>
          <div>
            <dt className="text-sm text-muted-foreground">Пригнати схоже зі США</dt>
            {estimate ? (
              <dd className="mt-1 text-2xl font-medium tabular-nums text-foreground" data-testid="import-total">
                <span className="text-base font-normal">орієнтовно </span>{formatUsd(estimate.total_usd_full, 0)}
                <span className="block text-sm font-normal text-muted-foreground">{formatUah(estimate.total_uah, 0)}</span>
              </dd>
            ) : (
              <dd className="mt-1 text-sm text-foreground">
                {data ? (
                  <>
                    Вартість порахує менеджер за вашою заявкою, або{' '}
                    <Link href="/calculator" className="text-link underline">порахуйте самі в калькуляторі</Link>.
                  </>
                ) : 'Рахуємо…'}
              </dd>
            )}
            {data && !formOpen && (
              <dd>
                <Button type="button" variant="outline" size="lg" className="mt-3 w-full sm:w-auto" onClick={() => setFormOpen(true)}>
                  {estimate ? 'Пригнати такий же' : 'Дізнатися вартість пригону'}
                </Button>
              </dd>
            )}
          </div>
        </dl>

        {estimate && (
          <>
            <p className="mt-3 text-sm text-foreground" data-testid="import-difference">
              {estimate.difference_usd === null
                ? 'Авто в оголошенні не розмитнене, тому суми напряму не порівнюються.'
                : differenceText(estimate.difference_usd)}
            </p>
            <div className="mt-3 space-y-1 text-xs text-muted-foreground" data-testid="import-disclaimer">
              <p>
                Орієнтовний розрахунок, не публічна оферта. Фактична вартість залежить від аукціону, стану авто та
                діючих ставок на дату розрахунку ({formatNoteDate(estimate.rates_date)}).
              </p>
              {estimate.rates_updated_on && <p>Ставки діють з {formatNoteDate(estimate.rates_updated_on)}.</p>}
              {!estimate.rules_confirmed && <p>Правила розрахунку ще не підтверджено брокером.</p>}
              {estimate.is_demo && <p>Частину ставок або ціну аналога ще не перевірено.</p>}
              {estimate.exchange_rate_warning && <p>{estimate.exchange_rate_warning}</p>}
            </div>
          </>
        )}
        <p className="mt-3 text-xs text-muted-foreground">Послугу пригону надає партнер, а не AUTOforYOU.</p>
      </Card>
      {formOpen && (
        <div className="mt-4">
          <LeadForm
            source="local_listing" localListingId={listing.id} vehicleLabel={car}
            calculation={calculation}
            defaultBudgetUsd={estimate ? budgetFrom(estimate.total_usd_full) : undefined}
            onNew={() => setFormOpen(false)} newLabel="Закрити"
          />
        </div>
      )}
    </section>
  );
}
