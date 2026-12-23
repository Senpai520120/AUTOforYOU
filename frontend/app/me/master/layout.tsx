import { requireModule } from '@/lib/site-settings';

export default async function MasterProfileLayout({ children }: { children: React.ReactNode }) {
  await requireModule('services');
  return children;
}
