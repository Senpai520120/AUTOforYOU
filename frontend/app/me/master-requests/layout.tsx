import { requireModule } from '@/lib/site-settings';

export default async function MasterRequestsLayout({ children }: { children: React.ReactNode }) {
  await requireModule('services');
  return children;
}
