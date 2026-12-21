'use client';
import type { ReactNode } from 'react';
import { sendMetric, type ClientMetricKey } from '@/lib/metrics';

/**
 * Counts clicks on links inside a block (13.1); a click on plain text is not counted. `display: contents` keeps the
 * layout, but the wrapper still is a DOM child: do not put it between a `space-y-*` parent and its sections.
 */
export default function MetricClickZone({ metric, children }: { metric: ClientMetricKey; children: ReactNode }) {
  return (
    <div className="contents" onClick={(e) => { if ((e.target as HTMLElement).closest('a')) sendMetric(metric); }}>
      {children}
    </div>
  );
}
