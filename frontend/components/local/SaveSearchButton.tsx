'use client';
import { useId, useState } from 'react';
import { countActiveFilters } from '@/lib/local-filters';
import { lotFiltersFromUrl } from '@/lib/lot-filters';
import type { SavedSearchKind } from '@/lib/types';
import { getErrorMessage } from '@/lib/errors';
import Modal from '@/components/ui/Modal';
import { useSearchParams } from 'next/navigation';
import { useSignedInAction } from '@/lib/use-signed-in-action';
import { localApi } from '@/api/local';
import { createSavedSearch, getSavedSearchConfig } from '@/api/saved-searches';
import { CircleAlert, CircleCheck, Search } from 'lucide-react';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Label } from '@/components/shadcn/label';
import { focusOnMount } from '@/lib/focus';
import { ICON_STROKE } from '@/lib/utils';

export default function SaveSearchButton({ kind = 'local' }: { kind?: SavedSearchKind }) {
  const isLot = kind === 'lot';
  const signedIn = useSignedInAction({ returnHere: true });
  const nameId = useId();
  const searchParams = useSearchParams();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  const [notify, setNotify] = useState(true);
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState('');
  // Mailing frequency comes from the backend (10-C6); until it arrives nothing is promised.
  const [scheduleText, setScheduleText] = useState('');

  // Only real filters count: `page`, `ordering` and a bare `price_currency` select nothing.
  const activeFilters = isLot
    ? Object.keys(lotFiltersFromUrl(searchParams)).length
    : countActiveFilters((k) => searchParams.get(k));
  if (activeFilters === 0) return null;

  /** The saved search keeps a name, not an id: it stays readable and survives a merge of two makes.
   * Several makes stay as ids, because the text parameter holds only one. */
  const currentFilters = async () => {
    if (isLot) return lotFiltersFromUrl(searchParams);
    const filters: Record<string, string> = {};
    searchParams.forEach((value, key) => {
      if (key !== 'page' && value !== '') filters[key] = value;
    });
    const { make_id: makeId, model_id: modelId, ...rest } = filters;
    if (!makeId || makeId.includes(',')) return filters;
    const make = (await localApi.makes()).find((m) => String(m.id) === makeId);
    if (make) rest.make = make.name;
    if (modelId) {
      const model = (await localApi.models(Number(makeId))).find((m) => String(m.id) === modelId);
      if (model) rest.model = model.name;
    }
    return rest;
  };

  const openForm = () => {
    // Auto-suggest name from active filters
    const yearMin = searchParams.get('year_min') ?? '';
    const suggest = (filters: Record<string, string>) =>
      [filters.make, filters.model, yearMin ? `від ${yearMin}` : ''].filter(Boolean).join(' ') || 'Мій пошук';
    setName('');
    currentFilters()
      .then((filters) => setName((typed) => typed || suggest(filters)))
      .catch(() => setName((typed) => typed || suggest({})));
    setDone(false);
    setError('');
    setOpen(true);
    getSavedSearchConfig()
      .then(c => setScheduleText(isLot ? c.lot_schedule_text : c.schedule_text))
      .catch(() => setScheduleText(''));
  };

  const handleSave = async () => {
    if (!name.trim()) return;
    setSaving(true);
    setError('');
    try {
      await createSavedSearch(name.trim(), await currentFilters(), notify, kind);
      setDone(true);
      setTimeout(() => setOpen(false), 1500);
    } catch (e) {
      // 400 carries the reason (filters error, per-user limit) — show it instead of a generic text.
      setError(getErrorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <Button type="button" variant="outline" onClick={() => signedIn(openForm)} className="border-primary text-primary hover:bg-primary/5 hover:text-primary">
        <Search strokeWidth={ICON_STROKE} aria-hidden="true" />
        Зберегти пошук
      </Button>

      {open && (
        <Modal title="Зберегти пошук" onClose={() => setOpen(false)} maxWidth="max-w-sm">
          <div>
            {done ? (
              <div ref={focusOnMount} tabIndex={-1} className="text-center py-4 outline-none">
                <CircleCheck className="mx-auto mb-2 size-10 text-success" strokeWidth={ICON_STROKE} aria-hidden="true" />
                <p className="font-medium text-foreground">Пошук збережено!</p>
                <p className="text-xs text-muted-foreground mt-1">Перегляньте у «Збережені пошуки»</p>
              </div>
            ) : (
              <>
                {error && (
                  <div role="alert" className="mb-3 flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm text-destructive">
                    <CircleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
                    {error}
                  </div>
                )}
                <Label htmlFor={nameId} className="mb-1.5">Назва</Label>
                <Input
                  id={nameId}
                  value={name}
                  onChange={e => setName(e.target.value)}
                  autoFocus
                />
                <label className="flex items-center gap-2 mt-3 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={notify}
                    onChange={e => setNotify(e.target.checked)}
                    className="size-4 rounded accent-primary"
                  />
                  <span className="text-sm text-foreground">
                    {isLot ? 'Отримувати сповіщення про нові лоти на сайті та в Telegram' : 'Отримувати сповіщення про нові авто'}
                  </span>
                </label>
                {scheduleText && <p className="text-xs text-muted-foreground mt-1 ml-6">{scheduleText}</p>}
                {isLot && searchParams.get('status') && (
                  <p className="text-xs text-muted-foreground mt-1 ml-6">Фільтр за статусом у підписку не входить.</p>
                )}
                <div className="flex gap-2 mt-4">
                  <Button type="button" variant="outline" onClick={() => setOpen(false)} className="flex-1">
                    Скасувати
                  </Button>
                  <Button type="button" onClick={handleSave} disabled={!name.trim() || saving} className="flex-1 font-medium">
                    {saving ? 'Збереження…' : 'Зберегти'}
                  </Button>
                </div>
              </>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}
