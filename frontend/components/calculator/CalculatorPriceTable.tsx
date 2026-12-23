import PriceTable from '@/components/calculator/PriceTable';
import { serverGet } from '@/lib/server-api';
import { getDemoNote } from '@/lib/site-config';
import type { PriceTableData } from '@/lib/types';

/** Nothing until the owner sets the example price in the admin (or while the API is down). */
export default async function CalculatorPriceTable() {
  const [data, demoNote] = await Promise.all([
    serverGet<{ table: PriceTableData | null }>('/api/v1/pricing/price-table/'), getDemoNote(),
  ]);
  if (!data?.table) return null;
  return (
    <div className="max-w-3xl mx-auto px-4 pb-10">
      <PriceTable table={data.table} demoNote={demoNote} />
    </div>
  );
}
