import { CALC_OPTIONS_PATH } from '@/api/pricing';
import { serverGet } from '@/lib/server-api';
import type { CalcRatesResponse } from '@/lib/types';
import CalculatorView from './CalculatorView';

// The form is in the first HTML: built in the browser it arrived late and pushed the page down. There is no
// loading.tsx here for the same reason.
export default async function CalculatorPage() {
  return <CalculatorView initial={await serverGet<CalcRatesResponse>(CALC_OPTIONS_PATH)} />;
}
