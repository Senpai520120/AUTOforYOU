'use client';
import { useEffect } from 'react';
import { trackHomeVisitOnce } from '@/lib/metrics';

/** Лічильник візитів головної (задача 13.1): нічого не показує, сторінка лишається серверною. */
export default function HomeVisitTracker() {
  useEffect(() => { trackHomeVisitOnce(); }, []);
  return null;
}
