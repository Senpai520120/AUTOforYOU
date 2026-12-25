'use client';
import Link from 'next/link';
import { useAuth } from '@/lib/auth-context';
import { ACCOUNT_MENU_LABELS } from '@/lib/labels';

/**
 * Раніше каталог вантажився на клієнті разом з JWT, і дилер бачив тут ще й
 * оптові лоти: ListingListView віддає їх тим, у кого is_verified_dealer.
 *
 * Каталог рендериться на сервері анонімно і кешується (serverGet), тому
 * для всіх однаковий (роздріб), а оптові лоти лишаються там, де для них
 * і є окремий розділ — /b2b. Авторизований SSR з cookie `access`
 * (serverGetAuthed, задача 1.4) для каталогу не використовується: він
 * вимкнув би кеш сторінки для всіх.
 *
 * Підказка показується тільки тим, хто має до неї доступ.
 */
export default function WholesaleHint() {
  const { user } = useAuth();

  if (!user?.is_verified_dealer) return null;

  return (
    <div className="mb-6 bg-link/10 border border-link/30 rounded-lg px-4 py-3 text-sm text-foreground">
      Ви перевірений дилер.{' '}
      <Link href="/b2b" className="font-medium underline hover:text-link">
        {ACCOUNT_MENU_LABELS.wholesale}
      </Link>
    </div>
  );
}
