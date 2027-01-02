'use client';
import { useEffect, useId, useState } from 'react';
import { localApi } from '@/api/local';
import type { CatalogItem } from '@/lib/types';
import Combobox from '@/components/ui/Combobox';
import { findItem, suggest } from '@/lib/catalog-search';

/** Make and model as typed text plus the catalogue ids found for it ('' — not recognised). */
export interface MakeModel {
  make: string;
  makeId: string;
  model: string;
  modelId: string;
}

/** `makes === null` while loading or when the request failed. */
export function useMakes() {
  const [makes, setMakes] = useState<CatalogItem[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
    localApi.makes()
      .then((rows) => { if (alive) { setMakes(rows); setError(null); } })
      .catch((e: unknown) => { if (alive) setError(e); });
    return () => { alive = false; };
  }, [attempt]);
  return { makes, error, retry: () => setAttempt((n) => n + 1) };
}

export function useModels(makeId: string) {
  const [loaded, setLoaded] = useState<{ makeId: string; rows: CatalogItem[] }>({ makeId: '', rows: [] });
  useEffect(() => {
    if (!makeId) return;
    let alive = true;
    localApi.models(Number(makeId))
      .then((rows) => { if (alive) setLoaded({ makeId, rows }); })
      .catch(() => { if (alive) setLoaded({ makeId, rows: [] }); });
    return () => { alive = false; };
  }, [makeId]);
  return loaded.makeId === makeId ? loaded.rows : [];
}

/** Fills what is missing once the lists arrive: the id for a typed name, the name for an id from the URL. */
function complete(text: string, id: string, items: CatalogItem[]): [string, string] {
  if (!id) return [text, findItem(items, text)?.id.toString() ?? ''];
  return [text || (items.find((i) => String(i.id) === id)?.name ?? ''), id];
}

interface FieldProps {
  label: string;
  value: string;
  items: CatalogItem[];
  onChange: (text: string) => void;
  placeholder?: string;
  labelClassName?: string;
  inputClassName?: string;
  required?: boolean;
  disabled?: boolean;
  error?: string;
  name?: string;
  id?: string;
  maxLength?: number;
}

/** A catalogue name as free text with suggestions, searchable by the name and by other spellings. */
export function CatalogField({ value, items, onChange, id, ...rest }: FieldProps) {
  const generated = useId();
  return (
    <Combobox
      {...rest}
      id={id ?? generated}
      value={value}
      onType={onChange}
      options={suggest(items, value).map((i) => ({ key: i.id, label: i.name }))}
      onPick={(option) => onChange(option.label)}
      autoHighlight={value !== ''}
    />
  );
}

interface Props {
  value: MakeModel;
  onChange: (value: MakeModel) => void;
  makes: CatalogItem[] | null;
  /** `useModels` of the parent, when it needs the list too. */
  models?: CatalogItem[];
  labelClassName: string;
  inputClassName?: string;
  required?: boolean;
  errors?: { make?: string; model?: string };
  /** Field names, for a form that is sent by the browser itself. */
  names?: { make: string; model: string };
  /** Several makes are picked, so there is no single list of models to offer. */
  modelDisabled?: boolean;
  /** Only what the person types or picks, not what is completed from the lists. */
  onTyped?: (value: MakeModel, field: 'make' | 'model') => void;
}

/** Two fields that share one grid with their neighbours, hence the fragment. */
export default function MakeModelSelect({ value, onChange, makes, models: given, required, errors, modelDisabled, names, onTyped, ...classes }: Props) {
  const own = useModels(given ? '' : value.makeId);
  const models = given ?? own;

  useEffect(() => {
    const [make, makeId] = complete(value.make, value.makeId, makes ?? []);
    const [model, modelId] = complete(value.model, value.modelId, models);
    if (make !== value.make || makeId !== value.makeId || model !== value.model || modelId !== value.modelId) {
      onChange({ make, makeId, model, modelId });
    }
  }, [value, onChange, makes, models]);

  const type = (next: MakeModel, field: 'make' | 'model') => {
    onChange(next);
    onTyped?.(next, field);
  };

  return (
    <>
      <CatalogField
        {...classes}
        name={names?.make}
        label={required ? 'Марка *' : 'Марка'}
        placeholder="напр. Toyota"
        required={required}
        error={errors?.make}
        value={value.make}
        items={makes ?? []}
        onChange={(make) => {
          const makeId = findItem(makes ?? [], make)?.id.toString() ?? '';
          const sameMake = makeId !== '' && makeId === value.makeId;
          type({ make, makeId, model: sameMake ? value.model : '', modelId: sameMake ? value.modelId : '' }, 'make');
        }}
      />
      <CatalogField
        {...classes}
        name={names?.model}
        label={required ? 'Модель *' : 'Модель'}
        placeholder={modelDisabled ? 'Лише для однієї марки' : 'напр. Camry'}
        disabled={modelDisabled}
        required={required}
        error={errors?.model}
        value={value.model}
        items={models}
        onChange={(model) => type({ ...value, model, modelId: findItem(models, model)?.id.toString() ?? '' }, 'model')}
      />
    </>
  );
}
