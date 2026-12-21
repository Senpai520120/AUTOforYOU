'use client';
import { useEffect } from 'react';
import { trackHomeVisitOnce } from '@/lib/metrics';

/** Counts home page visits (13.1). Renders nothing, so the page itself stays a server component. */
export default function HomeVisitTracker() {
  useEffect(() => { trackHomeVisitOnce(); }, []);
  return null;
}
