'use client';
import { Button } from '@/components/shadcn/button';

export const LANDING_FORM_ID = 'landing-lead';

/**
 * Sticky panel with the button «Залишити заявку» (mobile only, hidden from md).
 * It scrolls to the form and focuses the first field. The panel is below the cookie notice (z-40 vs z-50).
 */
export default function LandingMobileBar() {
  const open = () => {
    const form = document.getElementById(LANDING_FORM_ID);
    form?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    window.setTimeout(() => document.getElementById('lead-name')?.focus({ preventScroll: true }), 400);
  };
  return (
    <div data-testid="landing-mobile-bar"
      className="md:hidden fixed bottom-0 inset-x-0 z-40 bg-card border-t border-border px-4 py-3 shadow-lg">
      <Button type="button" onClick={open} size="lg" className="w-full font-medium">
        Залишити заявку
      </Button>
    </div>
  );
}
