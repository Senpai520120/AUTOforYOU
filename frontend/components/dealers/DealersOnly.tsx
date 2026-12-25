import EmptyState from '@/components/ui/EmptyState';
import { DEALER_APPLY_LABEL } from '@/lib/labels';
import { useSiteConfig } from '@/lib/use-site-config';

/** A tool of verified dealers opened by somebody else: leads to the application while it is accepted. */
export default function DealersOnly({ title }: { title: string }) {
  const applyOpen = useSiteConfig()?.dealers_enabled === true;
  return (
    <EmptyState title={title} hint={applyOpen ? 'Подайте заявку на статус дилера.' : undefined}
      action={applyOpen ? { label: DEALER_APPLY_LABEL, href: '/dealers/apply' } : undefined} />
  );
}
