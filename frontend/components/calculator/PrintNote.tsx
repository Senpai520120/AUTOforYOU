import { SITE_URL } from '@/lib/config';
import { formatDate, formatNumber } from '@/lib/format';
import { FUEL_LABELS } from '@/lib/labels';

const AUCTION_LABELS: Record<string, string> = { copart: 'Copart', iaai: 'IAAI' };

export interface PrintedVehicle {
  vehicle_year: number;
  fuel_type: string;
  engine_cc: number;
  hybrid_engine?: string | null;
  battery_capacity_kwh?: string | number | null;
  auction?: string;
}

/** «Авто 2019 р., бензин, двигун 2000 см³, аукціон Copart» — the car a calculation was made for. */
export function VehicleSummary({ vehicle: v }: { vehicle: PrintedVehicle }) {
  return (
    <p className="mb-4 text-sm text-foreground" data-testid="calc-vehicle">
      Авто {v.vehicle_year} р., {(FUEL_LABELS[v.fuel_type] ?? v.fuel_type).toLowerCase()}
      {v.hybrid_engine && ` (${v.hybrid_engine === 'diesel' ? 'дизельний' : 'бензиновий'} двигун)`},{' '}
      {v.battery_capacity_kwh ? <>батарея {v.battery_capacity_kwh} кВт·год</> : <>двигун {v.engine_cc} см³</>}
      {v.auction && <>, аукціон {AUCTION_LABELS[v.auction] ?? v.auction}</>}
    </p>
  );
}

/** Lines that exist only on the printed sheet. */
export default function PrintNote({ calculatedOn, usdToUah, shareUrl }: {
  calculatedOn: string;
  usdToUah?: string | null;
  shareUrl?: string | null;
}) {
  return (
    <div className="hidden print:block mt-3 text-xs text-foreground" data-testid="print-note">
      <p className="font-medium">Орієнтовний розрахунок, не публічна оферта.</p>
      <p>
        AUTOforYOU, {SITE_URL}. Дата розрахунку: {formatDate(calculatedOn)}
        {usdToUah && <>, курс {formatNumber(usdToUah)} грн за $</>}.
      </p>
      {shareUrl && <p className="break-all">Посилання на розрахунок: {shareUrl}</p>}
    </div>
  );
}
