import { requireModule } from '@/lib/site-settings';

export default async function ServiceRequestsLayout({ children }: { children: React.ReactNode }) {
  await requireModule('services');
  return children;
}
