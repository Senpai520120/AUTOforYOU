'use client';
import { useEffect, useState } from 'react';
import { pricingApi } from '@/api/pricing';
import type { CalcRatesResponse } from '@/lib/types';

/**
 * The calculator reference data: the server's copy for the first paint, then the current one from the API.
 * A failed request is reported only when there is nothing to show: a form being filled in is not taken away.
 */
export function useCalcOptions(initial: CalcRatesResponse | null) {
  const [data, setData] = useState(initial);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [retrying, setRetrying] = useState(false);

  useEffect(() => {
    let alive = true;
    pricingApi.options()
      .then((d) => { if (alive) { setData(d); setFailed(false); } })
      .catch(() => { if (alive) setFailed(true); })
      .finally(() => { if (alive) setRetrying(false); });
    return () => { alive = false; };
  }, [attempt]);

  const retry = () => {
    if (retrying) return;
    setRetrying(true);
    setAttempt((n) => n + 1);
  };
  return { data, failed: failed && !data, retrying, retry };
}
