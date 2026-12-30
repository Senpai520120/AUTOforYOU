'use client';
import { useLinkStatus } from 'next/link';

/**
 * Put inside a <Link> to a page the server renders: until it answers, a spinner covers the nearest positioned
 * block. There is no loading.tsx on purpose: a 404 stays a 404 and filters do not blink.
 */
export default function LinkPending() {
  const { pending } = useLinkStatus();
  if (!pending) return null;
  return (
    <span aria-hidden="true" data-testid="link-pending"
      className="link-pending pointer-events-none absolute inset-0 z-10 flex items-center justify-center rounded-[inherit] bg-background/60">
      <span className="size-6 rounded-full border-2 border-primary/20 border-t-primary motion-safe:animate-spin" />
    </span>
  );
}
