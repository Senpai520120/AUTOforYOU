'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import MobileActionBar, { mobileBarButtonClass } from '@/components/ui/MobileActionBar';
import { trackEvent } from '@/lib/analytics';
import { sendMetric } from '@/lib/metrics';
import { MOBILE_BAR_LABELS } from '@/lib/labels';


function countClick(): void {
  sendMetric('mobile_bar_click');
  trackEvent('mobile_bar_click', { source: 'home' });
}

/**
 * Sticky mobile bar «Залишити заявку / Telegram» on the home page, where the request form is; the listing
 * and model pages have their own bars. Not on the calculator: it would cover the form, and the result has its
 * own button. While requests are closed (no partner in the settings) only Telegram is offered.
 */
export default function LeadActionBar({ telegramUrl, leadsOpen }: { telegramUrl: string; leadsOpen: boolean }) {
  const pathname = usePathname();
  if (pathname !== '/') return null;
  return (
    <MobileActionBar
      label="Заявка й Telegram"
      actions={[
        ...(leadsOpen ? [{
          key: 'lead',
          node: (
            <Link href="/#home-lead" onClick={countClick}
              className={`${mobileBarButtonClass} bg-accent text-accent-foreground hover:bg-accent/90`}>
              {MOBILE_BAR_LABELS.lead}
            </Link>
          ),
        }] : []),
        ...(telegramUrl ? [{
          key: 'telegram',
          node: (
            <a href={telegramUrl} target="_blank" rel="noopener noreferrer"
              onClick={() => { countClick(); sendMetric('telegram_click'); }}
              className={`${mobileBarButtonClass} border border-input text-foreground hover:bg-muted`}>
              Telegram
            </a>
          ),
        }] : []),
      ]}
    />
  );
}
