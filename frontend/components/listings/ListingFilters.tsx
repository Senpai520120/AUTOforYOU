'use client';
import { isPlainEnter } from '@/lib/keyboard';
import { useRouter, useSearchParams } from 'next/navigation';
import { useCallback, useId } from 'react';
import { IMPORT_FUEL_LABELS, IMPORT_STATUS_LABELS, optionsOf } from '@/lib/labels';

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
        <label htmlFor={fid('f1')} className="block text-xs font-medium text-muted-foreground mb-1">Статус</label>
        <select id={fid('f1')}
          className="border border-input rounded px-2 py-1.5 text-sm"
          value={params.get('status') ?? ''}
          onChange={e => update('status', e.target.value)}
        >
          <option value="">Все</option>
          {optionsOf(IMPORT_STATUS_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      </div>
      <div>
        <label htmlFor={fid('f2')} className="block text-xs font-medium text-muted-foreground mb-1">Топливо</label>
        <select id={fid('f2')}
          className="border border-input rounded px-2 py-1.5 text-sm"
          value={params.get('fuel_type') ?? ''}
          onChange={e => update('fuel_type', e.target.value)}
        >
          <option value="">Все</option>
          {optionsOf(IMPORT_FUEL_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      </div>
      <div>
        <label htmlFor={fid('f3')} className="block text-xs font-medium text-muted-foreground mb-1">Макс. цена ($)</label>
        <input id={fid('f3')}
          type="number"
          className="border border-input rounded px-2 py-1.5 text-sm w-28"
          placeholder="без лимита"
          defaultValue={params.get('max_price') ?? ''}
          onBlur={e => update('max_price', e.target.value)}
        />
      </div>
      <div>
        <label htmlFor={fid('f4')} className="block text-xs font-medium text-muted-foreground mb-1">Поиск</label>
        <input id={fid('f4')}
          type="text"
          className="border border-input rounded px-2 py-1.5 text-sm w-44"
          placeholder="марка, модель, VIN"
          defaultValue={params.get('search') ?? ''}
          onBlur={e => update('search', e.target.value)}
          onKeyDown={e => { if (isPlainEnter(e)) update('search', (e.target as HTMLInputElement).value); }}
        />
      </div>
    </div>
  );
}
