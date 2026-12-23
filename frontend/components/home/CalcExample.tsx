import Link from 'next/link';
import LandingCalc from '@/components/landing/LandingCalc';
import type { LandingDetail } from '@/lib/types';

/**
 * The calculation of one published model page (13.17), rendered by the same component as that page,
 * so the sums cannot differ. Nothing here is computed or written by hand.
 */
export default function CalcExample({ page, demoNote }: { page: LandingDetail; demoNote: string | null }) {
  return (
    <section aria-labelledby="calc-example-heading" data-testid="home-calc-example" className="max-w-3xl">
      <h2 id="calc-example-heading" className="mb-6 text-2xl font-medium text-foreground">
        Приклад розрахунку: {page.make} {page.model}
      </h2>
      <LandingCalc calculation={page.calculation} termText="" includedText="" demoNote={demoNote} />
      <Link href={`/prigon/${page.slug}`} className="mt-4 inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80">
        Сторінка моделі з цим розрахунком
      </Link>
    </section>
  );
}
