import type { Metadata } from 'next';
import { ACCOUNT_MENU_LABELS } from '@/lib/labels';
import { requireModule } from '@/lib/site-settings';

// The module is frozen by a backend flag (task 2.8): without the flag the pages return 404.
// Rendered on each request, otherwise during build (backend unavailable) the 404 would be baked in forever.
export const dynamic = 'force-dynamic';

export const metadata: Metadata = {
  title: ACCOUNT_MENU_LABELS.wholesale,
  robots: { index: false, follow: false },
};

export default async function B2BLayout({ children }: { children: React.ReactNode }) {
  await requireModule('b2b');
  return children;
}
