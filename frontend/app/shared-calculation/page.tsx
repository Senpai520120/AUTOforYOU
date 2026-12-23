import type { Metadata } from 'next';
import SharedCalculationView from '@/components/calculator/SharedCalculationView';
import { buildMetadata } from '@/lib/seo';

// A private link: never indexed and not in the sitemap.
export const metadata: Metadata = buildMetadata({
  title: 'Розрахунок за посиланням',
  description: 'Збережений орієнтовний розрахунок вартості авто «під ключ».',
  path: '/shared-calculation',
  noindex: true,
  followLinks: false,
});

export default function SharedCalculationPage() {
  return <SharedCalculationView />;
}
