import Link from 'next/link';
import { Button } from '@/components/shadcn/button';
import { Card } from '@/components/shadcn/card';

/** On somebody else's ad: a request to the masters of the car's city, filled in from the ad. */
export default function InspectionOffer({ listingId, cityName }: { listingId: number; cityName: string }) {
  return (
    <section aria-labelledby="inspection-title" className="mt-8" data-testid="inspection-offer">
      <Card className="gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 id="inspection-title" className="text-lg font-medium text-foreground">Подобається авто? Перевірте його з майстром</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Опишіть, що оглянути: майстри ({cityName}) запропонують ціну, а ви оберете одного. Заявка безкоштовна.
          </p>
        </div>
        <Button asChild variant="outline" className="w-full sm:w-auto">
          <Link href={`/services/request?listing=${listingId}`}>Перевірити перед покупкою</Link>
        </Button>
      </Card>
    </section>
  );
}
