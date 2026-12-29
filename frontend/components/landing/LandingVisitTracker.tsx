'use client';
import { useEffect } from 'react';
import { trackLandingVisitOnce } from '@/lib/metrics';

/** Visit counter of the landing (task 9.50): shows nothing, the page stays server-rendered. */
export default function LandingVisitTracker() {
  useEffect(() => { trackLandingVisitOnce(); }, []);
  return null;
}
