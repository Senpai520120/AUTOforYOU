import type { Metadata } from 'next';
import { requireModule } from '@/lib/site-settings';

export const metadata: Metadata = { title: 'Заявка для всіх майстрів', robots: { index: false } };

export default async function OpenRequestLayout({ children }: { children: React.ReactNode }) {
  await requireModule('service_feed');
  return children;
}
