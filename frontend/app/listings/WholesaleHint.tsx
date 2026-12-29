'use client';
import Link from 'next/link';
import { useAuth } from '@/lib/auth-context';
import { ACCOUNT_MENU_LABELS } from '@/lib/labels';

/**
 * It used to load the catalog on the client together with the JWT, so a dealer also saw
 * wholesale lots here: ListingListView returns them to those with is_verified_dealer.
 *
 * The catalog is rendered on the server anonymously and cached (serverGet), so
 * it is the same for everyone (retail), and wholesale lots stay where they have
 * their own section — /b2b. Authorized SSR with the `access` cookie
 * (serverGetAuthed, task 1.4) is not used for the catalog: it would
 * turn off the page cache for everyone.
 *
 * The hint is shown only to those who have access to it.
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
