import Link from 'next/link';
import { CATALOG_LABEL } from '@/lib/labels';
import { Construction } from 'lucide-react';

/** Stub of a closed section. section — C2C disabled; posting — seed mode, posting still closed. */
export default function ComingSoon({ variant = 'section' }: { variant?: 'section' | 'posting' }) {
  const posting = variant === 'posting';
  return (
    <div className="max-w-xl mx-auto text-center py-16" data-testid="c2c-coming-soon">
      <Construction className="mx-auto mb-4 size-10 text-muted-foreground" strokeWidth={1.5} aria-hidden="true" />
      <h1 className="text-2xl font-medium text-foreground mb-2">
        {posting ? 'Подача оголошень скоро відкриється' : `${CATALOG_LABEL} — незабаром`}
      </h1>
      <p className="text-muted-foreground mb-6">
        {posting
          ? 'Зараз оголошення додає команда сайту. Перегляньте каталог.'
          : 'Розділ ще готується до запуску. Тим часом порахуйте вартість авто з США.'}
      </p>
      <Link
        href={posting ? '/ua' : '/calculator'}
        className="inline-block bg-primary hover:bg-primary/90 text-primary-foreground font-medium px-6 py-2.5 rounded-xl transition-colors"
      >
        {posting ? 'Перейти до каталогу' : 'Перейти до калькулятора'}
      </Link>
    </div>
  );
}
