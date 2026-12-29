'use client';
import { isPlainEnter } from '@/lib/keyboard';
import { useRouter, useSearchParams } from 'next/navigation';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { IMPORT_FUEL_LABELS, IMPORT_STATUS_LABELS, LOT_FILTER_LABELS, optionsOf } from '@/lib/labels';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import NumberInput from '@/components/forms/NumberInput';
import { normalizeNumber } from '@/lib/number-input';

export default function ListingFilters() {
  const router = useRouter();
  const committed = useSearchParams();
  // What was chosen but has not opened yet: on a slow network a second choice must not drop the first one.
  const [chosen, setChosen] = useState({ from: committed, params: new URLSearchParams(committed.toString()) });
  const params = chosen.from === committed ? chosen.params : committed;
  const baseId = useId();
  const fid = (k: string) => `${baseId}-${k}`;

  const update = useCallback((key: string, value: string) => {
    // Leaving an unchanged field must not send the visitor back to the first page.
    if (value === (params.get(key) ?? '')) return;
    const p = new URLSearchParams(params.toString());
    if (value) p.set(key, value); else p.delete(key);
    p.delete('page');
    setChosen({ from: committed, params: p });
    router.push(`/listings?${p.toString()}`);
  }, [params, committed, router]);

  // Not a key as on the price: Enter searches with the focus in the field.
  const search = params.get('search') ?? '';
  const searchRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (searchRef.current && searchRef.current !== document.activeElement) searchRef.current.value = search;
  }, [search]);

  return (
    <div className="bg-card border border-border rounded-xl p-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
      <div>
        <label htmlFor={fid('f1')} className={FIELD_LABEL_CLASS}>{LOT_FILTER_LABELS.status}</label>
        <select id={fid('f1')}
          className={FIELD_CLASS}
          value={params.get('status') ?? ''}
          onChange={e => update('status', e.target.value)}
        >
          <option value="">{LOT_FILTER_LABELS.all}</option>
          {optionsOf(IMPORT_STATUS_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      </div>
      <div>
        <label htmlFor={fid('f2')} className={FIELD_LABEL_CLASS}>{LOT_FILTER_LABELS.fuel}</label>
        <select id={fid('f2')}
          className={FIELD_CLASS}
          value={params.get('fuel_type') ?? ''}
          onChange={e => update('fuel_type', e.target.value)}
        >
          <option value="">{LOT_FILTER_LABELS.all}</option>
          {optionsOf(IMPORT_FUEL_LABELS).map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      </div>
      <div>
        <label htmlFor={fid('f3')} className={FIELD_LABEL_CLASS}>{LOT_FILTER_LABELS.maxPrice}</label>
        <NumberInput plain integer min={0} id={fid('f3')}
          className={FIELD_CLASS}
          placeholder={LOT_FILTER_LABELS.noLimit}
          key={params.get('max_price') ?? ''} // «Back» and a reset change it from outside
          defaultValue={params.get('max_price') ?? ''}
          onBlur={e => { if (e.target.validity.valid) update('max_price', normalizeNumber(e.target.value)); }}
          onKeyDown={e => {
            const field = e.target as HTMLInputElement;
            if (isPlainEnter(e) && field.validity.valid) update('max_price', normalizeNumber(field.value));
          }}
        />
      </div>
      <div>
        <label htmlFor={fid('f4')} className={FIELD_LABEL_CLASS}>{LOT_FILTER_LABELS.search}</label>
        <input id={fid('f4')}
          ref={searchRef}
          type="text"
          className={FIELD_CLASS}
          placeholder={LOT_FILTER_LABELS.searchHint}
          defaultValue={search}
          onBlur={e => update('search', e.target.value)}
          onKeyDown={e => { if (isPlainEnter(e)) update('search', (e.target as HTMLInputElement).value); }}
        />
      </div>
    </div>
  );
}
