'use client';
import { Button } from '@/components/shadcn/button';
/**
 * The button «Залишити заявку» next to the summary (10.12): it does not submit, but leads to the request form
 * (scroll + focus on the first field). If there is no form on the page (success screen), it does nothing.
 */
export function scrollToLeadForm(): void {
  const form = document.querySelector<HTMLElement>('[data-testid="lead-form"]');
  if (!form) return;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  form.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  document.getElementById('lead-name')?.focus({ preventScroll: true });
}

export default function LeadCta({ className = '' }: { className?: string }) {
  return (
    <Button type="button" size="lg" data-testid="lead-cta" onClick={scrollToLeadForm}
      className={`font-medium ${className}`}>
      Залишити заявку
    </Button>
  );
}
