'use client';
import type { ReactNode } from 'react';
import { sendMetric, type ClientMetricKey } from '@/lib/metrics';

/**
 * Рахує кліки по посиланнях усередині блоку (задача 13.1). Обгортка не впливає на вигляд (`display: contents`);
 * клік не по посиланню (текст, порожнє місце) не рахується.
 */
export default function MetricClickZone({ metric, children }: { metric: ClientMetricKey; children: ReactNode }) {
  return (
    <div
      className="contents"
      onClick={(e) => {
        if ((e.target as HTMLElement).closest('a')) sendMetric(metric);
      }}
    >
      {children}
    </div>
  );
}
