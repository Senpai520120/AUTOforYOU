'use client';
import { useId } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { FIELD_CLASS } from './field-classes';
import { cn } from '@/lib/utils';

export default function LocalSortSelect() {
  const router = useRouter();
  const sp = useSearchParams();
  const id = useId();
  const value = sp.get('ordering') ?? '-created_at';

  function onChange(next: string) {
    const p = new URLSearchParams(sp.toString());
    p.set('ordering', next);
    p.delete('page');
    router.push(`/ua?${p.toString()}`);
  }

  return (
    <div className="flex items-center gap-2">
      <label htmlFor={id} className="text-sm font-medium text-foreground">Сортування</label>
      <select id={id} className={cn(FIELD_CLASS, 'w-auto')} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="-created_at">Новіші спочатку</option>
        <option value="created_at">Старіші спочатку</option>
        <option value="price">Ціна ↑</option>
        <option value="-price">Ціна ↓</option>
        <option value="-year">Рік: новіші</option>
        <option value="year">Рік: старіші</option>
        <option value="mileage_km">Пробіг: менший</option>
        <option value="-mileage_km">Пробіг: більший</option>
      </select>
    </div>
  );
}
