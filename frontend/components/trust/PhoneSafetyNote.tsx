'use client';
import { useEffect, useRef } from 'react';
import { ShieldAlert } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';
import { useSiteConfig } from '@/lib/use-site-config';

/** 9.6: short advice next to a revealed phone. Text: SiteSettings.phone_safety_note; empty = nothing. */
export default function PhoneSafetyNote() {
  const text = useSiteConfig()?.phone_safety_note?.trim();
  const ref = useRef<HTMLParagraphElement>(null);
  // The phone may be revealed from the mobile bar, with this block out of view.
  useEffect(() => {
    if (text) ref.current?.scrollIntoView({ block: 'nearest' });
  }, [text]);
  if (!text) return null;
  return (
    <p ref={ref} role="note" data-testid="phone-safety-note" className="mt-2 flex scroll-mb-24 items-start gap-2 text-xs text-foreground">
      <ShieldAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
      {text}
    </p>
  );
}
