'use client';
import { isPlainEnter } from '@/lib/keyboard';
import { useRouter, useSearchParams } from 'next/navigation';
import { useCallback, useId } from 'react';
import { IMPORT_FUEL_LABELS, IMPORT_STATUS_LABELS, LOT_FILTER_LABELS, optionsOf } from '@/lib/labels';
import NumberInput from '@/components/forms/NumberInput';
import { normalizeNumber } from '@/lib/number-input';

export default function ListingFilters() {
  const router = useRouter();
  const params = useSearchParams();
  const baseId = useId();
  const fid = (k: string) => `${baseId}-${k}`;

  const update = useCallback((key: string, value: string) => {
    const p = new URLSearchParams(params.toString());
    if (value) p.set(key, value); else p.delete(key);
    p.delete('page');
    router.push(`/listings?${p.toString()}`);
  }, [params, router]);

  return (
    <div className="bg-card border border-border rounded-xl p-4 flex flex-wrap gap-3 items-end">
      <div>
        <label htmlFor={fid('f1')} className="block text-xs font-medium text-muted-foreground mb-1">{LOT_FILTER_LABELS.status}</label>
        <select id={fid('f1')}
          className="border border-input rounded px-2 py-1.5 text-sm"
          value={params.get('status') ?? ''}
          onChange={e => update('status', e.target.value)}
        >
          <option value="">{LOT_FILTER_LABELS.all}</option>
          {optionsOf(IMPORT_STATUS_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      </div>
      <div>
        <label htmlFor={fid('f2')} className="block text-xs font-medium text-muted-foreground mb-1">{LOT_FILTER_LABELS.fuel}</label>
        <select id={fid('f2')}
          className="border border-input rounded px-2 py-1.5 text-sm"
          value={params.get('fuel_type') ?? ''}
          onChange={e => update('fuel_type', e.target.value)}
        >
          <option value="">{LOT_FILTER_LABELS.all}</option>
          {optionsOf(IMPORT_FUEL_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      </div>
      <div>
        <label htmlFor={fid('f3')} className="block text-xs font-medium text-muted-foreground mb-1">{LOT_FILTER_LABELS.maxPrice}</label>
        <NumberInput plain integer min={0} id={fid('f3')}
          className="border border-input rounded px-2 py-1.5 text-sm w-28"
          placeholder={LOT_FILTER_LABELS.noLimit}
          defaultValue={params.get('max_price') ?? ''}
          onBlur={e => { if (e.target.validity.valid) update('max_price', normalizeNumber(e.target.value)); }}
        />
      </div>
      <div>
        <label htmlFor={fid('f4')} className="block text-xs font-medium text-muted-foreground mb-1">{LOT_FILTER_LABELS.search}</label>
        <input id={fid('f4')}
          type="text"
          className="border border-input rounded px-2 py-1.5 text-sm w-44"
          placeholder={LOT_FILTER_LABELS.searchHint}
          defaultValue={params.get('search') ?? ''}
          onBlur={e => update('search', e.target.value)}
          onKeyDown={e => { if (isPlainEnter(e)) update('search', (e.target as HTMLInputElement).value); }}
        />
      </div>
    </div>
  );
}
