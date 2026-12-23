import { requireModule } from '@/lib/site-settings';

export default async function RequestFeedLayout({ children }: { children: React.ReactNode }) {
  await requireModule('service_feed');
  return children;
}
