import { requireModule } from '@/lib/site-settings';

// The module is frozen by a backend flag (task 2.8): without the flag the pages return 404.
// Rendered on each request, otherwise during build (backend unavailable) the 404 would be baked in forever.
export const dynamic = 'force-dynamic';

export default async function ShipmentsLayout({ children }: { children: React.ReactNode }) {
  await requireModule('shipments');
  return children;
}
