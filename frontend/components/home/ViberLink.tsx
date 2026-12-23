'use client';
import type { ReactNode } from 'react';
import { sendMetric } from '@/lib/metrics';

/** The Viber link from the site settings (13.22); renders nothing while the field is empty. */
export default function ViberLink({ url, className, children = 'Viber' }: {
  url?: string;
  className?: string;
  children?: ReactNode;
}) {
  if (!url) return null;
  return (
    <a href={url} className={className} data-testid="viber-link" onClick={() => sendMetric('viber_click')}>
      {children}
    </a>
  );
}
