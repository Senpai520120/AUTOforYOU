import { CircleHelp } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

/**
 * Short definitions of customs terms, shown in place without leaving the page (10.36 item 20).
 * Wording avoids rates: actual rates come from the tariff tables and appear in the row label.
 */
export const TERMS = {
  excise: 'Акциз — податок на ввезене авто. Для легкових залежить від об’єму двигуна й віку авто (для електромобілів — від ємності батареї), рахується в євро.',
  duty: 'Мито — ввізний платіж: відсоток від митної вартості: ціна авто плюс доставка до кордону.',
  vat: 'ПДВ — податок на додану вартість. Рахується від суми митної вартості, мита та акцизу.',
  pension: 'Пенсійний збір — разовий платіж при першій реєстрації авто в Україні. Відсоток залежить від вартості авто; електромобілі звільнені.',
  turnkey: '«Під ключ» — усі витрати до реєстрації в Україні: авто, збори аукціону, доставка, розмитнення й послуги.',
} as const;

export type TermKey = keyof typeof TERMS;

/**
 * Disclosure instead of a hover tooltip: works on touch, keyboard and screen readers, needs no
 * positioning, and the text stays readable while the user compares rows.
 */
export default function TermHint({ term, label }: { term: TermKey; label: string }) {
  return (
    <details className="group inline print:hidden" data-testid={`term-${term}`}>
      <summary
        aria-label={`Що таке ${label}?`}
        className="inline-flex size-11 -my-3 cursor-pointer list-none items-center justify-center rounded-full align-middle text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden"
      >
        <CircleHelp className="size-4" strokeWidth={ICON_STROKE} aria-hidden="true" />
      </summary>
      <p className="mt-1 block max-w-prose text-xs leading-snug text-muted-foreground">{TERMS[term]}</p>
    </details>
  );
}
