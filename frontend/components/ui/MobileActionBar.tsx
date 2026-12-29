'use client';
/**
 * Bottom action bar on the mobile card (task 6.6).
 *
 * - Only `< md`; fixed at the bottom, with allowance for `env(safe-area-inset-bottom)`.
 * - While the cookie banner is visible, it stands above it (`--cookie-banner-h` is written by CookieBanner).
 * - Hidden while the focus is in an input field (on-screen keyboard); below the modals (z-40 < z-50).
 * - The page ends above it, the footer included: `body:has([data-mobile-bar])` in globals.css keeps the space.
 * - A click is counted in internal counters without personal data (`mobile_bar_click`, 8.7) and, only with
 * consent,
 *   in analytics (3.5) — only on the buttons of the panel itself (`countBarClick` in their onClick);
 *   a failed send for the action does not affect it. Dialogs are not rendered in the panel: «Написати» opens
 *   the same dialog on the page (otherwise the modal would end up inside the fixed panel).
 */
import { useEffect, useState, type ReactNode } from 'react';
import { trackEvent } from '@/lib/analytics';
import { sendMetric } from '@/lib/metrics';

export interface MobileAction {
  key: string;
  /** A ready element (a link, a button, or a component with its own dialog). */
  node: ReactNode;
}

const TEXT_INPUT = 'input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]):not([type=hidden]), textarea, select, [contenteditable="true"]';

export const mobileBarButtonClass =
  'flex w-full min-h-11 items-center justify-center rounded-lg px-3 py-2.5 text-sm font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-ring';

function useTyping(): boolean {
  const [typing, setTyping] = useState(false);
  useEffect(() => {
    const update = () => {
      const el = document.activeElement;
      setTyping(!!el && el instanceof Element && el.matches(TEXT_INPUT));
    };
    const onOut = () => window.setTimeout(update, 0); // activeElement is updated after focusout
    document.addEventListener('focusin', update);
    document.addEventListener('focusout', onOut);
    return () => {
      document.removeEventListener('focusin', update);
      document.removeEventListener('focusout', onOut);
    };
  }, []);
  return typing;
}

export function countBarClick(): void {
  sendMetric('mobile_bar_click');
  trackEvent('mobile_bar_click', { source: 'listing' });
}

export default function MobileActionBar({ actions, label = 'Дії з оголошенням' }: {
  actions: MobileAction[];
  label?: string;
}) {
  const typing = useTyping();
  if (!actions.length) return null;
  return (
    <nav
      aria-label={label}
      data-testid="mobile-action-bar"
      data-mobile-bar
      hidden={typing}
      className="md:hidden fixed inset-x-0 z-40 border-t border-border bg-card/95 backdrop-blur px-3 pt-2 shadow-[0_-2px_8px_rgba(0,0,0,0.06)]"
      style={{
        bottom: 'var(--cookie-banner-h, 0px)',
        paddingBottom: 'calc(0.5rem + env(safe-area-inset-bottom))',
      }}
    >
      <div className="mx-auto flex max-w-5xl gap-2">
        {actions.map((a) => (
          // Buttons from other components (WriteSellerButton) are also not less than 44 px.
          <div key={a.key} className="min-w-0 flex-1 [&>a]:min-h-11 [&>button]:min-h-11">{a.node}</div>
        ))}
      </div>
    </nav>
  );
}
