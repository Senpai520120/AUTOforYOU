import Link from 'next/link';
import CaseCards from '@/components/home/CaseCards';
import { CASES_LABEL } from '@/lib/labels';
import type { ImportCaseRow } from '@/lib/types';

const HOME_CASES_LIMIT = 2;

/** Home block of published cases; renders nothing until there is one. */
export default function CasesTeaser({ cases }: { cases: ImportCaseRow[] }) {
  if (cases.length === 0) return null;
  return (
    <section aria-labelledby="cases-heading" data-testid="home-cases">
      <h2 id="cases-heading" className="mb-6 text-2xl font-medium text-foreground">{CASES_LABEL}</h2>
      <CaseCards cases={cases.slice(0, HOME_CASES_LIMIT)} />
      <Link href="/cases" className="mt-4 inline-flex min-h-11 items-center text-link underline underline-offset-4 hover:text-link/80">
        Усі кейси
      </Link>
    </section>
  );
}
