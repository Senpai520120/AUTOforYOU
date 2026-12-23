'use client';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import MobileActionBar, { mobileBarButtonClass } from '@/components/ui/MobileActionBar';
import { trackEvent } from '@/lib/analytics';
import { sendMetric } from '@/lib/metrics';
import { MOBILE_BAR_LABELS } from '@/lib/labels';

/** The pages without an object of their own to write about (13.15); listing and model pages have their bars. */
const PAGES = ['/', '/calculator'];

function countClick(): void {
  sendMetric('mobile_bar_click');
  trackEvent('mobile_bar_click', { source: 'home' });
}

/**
 * Sticky mobile bar «Залишити заявку / Telegram». The request form is on the home page.
 * On the calculator the bar steps aside once a result is shown: the result has its own total bar and button.
 */
export default function LeadActionBar({ telegramUrl }: { telegramUrl: string }) {
  const pathname = usePathname();
  if (!PAGES.includes(pathname)) return null;
  return (
    <div className="[body:has([data-testid=calc-result])_&]:hidden">
      <MobileActionBar
        label="Заявка й Telegram"
        actions={[
          {
            key: 'lead',
            node: (
              <Link href="/#home-lead" onClick={countClick}
                className={`${mobileBarButtonClass} bg-accent text-accent-foreground hover:bg-accent/90`}>
                {MOBILE_BAR_LABELS.lead}
              </Link>
            ),
          },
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
    </div>
  );
}
