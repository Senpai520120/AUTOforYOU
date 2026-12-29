'use client';
import { Button } from '@/components/shadcn/button';
import MobileActionBar from '@/components/ui/MobileActionBar';

export const LANDING_FORM_ID = 'landing-lead';

/**
 * Sticky panel with the button «Залишити заявку» (mobile only, hidden from md).
 * It scrolls to the form and focuses the first field.
 */
export default function LandingMobileBar() {
  const open = () => {
    const form = document.getElementById(LANDING_FORM_ID);
    form?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    window.setTimeout(() => document.getElementById('lead-name')?.focus({ preventScroll: true }), 400);
  };
  return (
    <MobileActionBar
      label="Заявка на пригон"
      actions={[{
        key: 'lead',
        node: (
          <Button type="button" onClick={open} size="lg" className="w-full font-medium">
            Залишити заявку
          </Button>
        ),
      }]}
    />
  );
}
