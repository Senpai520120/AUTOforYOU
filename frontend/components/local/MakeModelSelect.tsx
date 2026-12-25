'use client';
import { useEffect, useId, useState } from 'react';
import { localApi } from '@/api/local';
import type { CatalogItem } from '@/lib/types';
import { Input } from '@/components/shadcn/input';

/** Make and model as typed text plus the catalogue ids found for it ('' — not recognised). */
export interface MakeModel {
  make: string;
  makeId: string;
  model: string;
  modelId: string;
}

const normalize = (text: string) => text.replace(/\s+/g, '').toLocaleLowerCase('uk');

function findItem(items: CatalogItem[], text: string): CatalogItem | undefined {
  const key = normalize(text);
  return key ? items.find((i) => normalize(i.name) === key || i.aliases.includes(key)) : undefined;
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
  placeholder: string;
  labelClassName: string;
  inputClassName?: string;
  required?: boolean;
  disabled?: boolean;
  error?: string;
  name?: string;
}

/** The list shows names. Another spelling is added only when it is what has been typed: else the browser hides the option. */
export function otherSpelling(item: CatalogItem, value: string): string | undefined {
  const typed = normalize(value);
  return typed && !normalize(item.name).includes(typed) ? item.aliases.find((a) => a.includes(typed)) : undefined;
}

/** Text input with a native suggestion list: searchable by the name and by other spellings. */
function CatalogField({ label, value, items, onChange, labelClassName, inputClassName, error, ...rest }: FieldProps) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className={labelClassName}>{label}</label>
      <Input
        id={id}
        list={`${id}-options`}
        className={inputClassName}
        value={value}
        autoComplete="off"
        aria-invalid={!!error}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(e) => onChange(e.target.value)}
        {...rest}
      />
      <datalist id={`${id}-options`}>
        {items.map((i) => <option key={i.id} value={i.name}>{otherSpelling(i, value)}</option>)}
      </datalist>
      {error && <p id={`${id}-error`} role="alert" className="mt-1 text-xs text-destructive">{error}</p>}
    </div>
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
}

/** Two fields that share one grid with their neighbours, hence the fragment. */
export default function MakeModelSelect({ value, onChange, makes, models: given, required, errors, modelDisabled, names, ...classes }: Props) {
  const own = useModels(given ? '' : value.makeId);
  const models = given ?? own;

  useEffect(() => {
    const [make, makeId] = complete(value.make, value.makeId, makes ?? []);
    const [model, modelId] = complete(value.model, value.modelId, models);
    if (make !== value.make || makeId !== value.makeId || model !== value.model || modelId !== value.modelId) {
      onChange({ make, makeId, model, modelId });
    }
  }, [value, onChange, makes, models]);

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
          onChange({ make, makeId, model: sameMake ? value.model : '', modelId: sameMake ? value.modelId : '' });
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
        onChange={(model) => onChange({ ...value, model, modelId: findItem(models, model)?.id.toString() ?? '' })}
      />
    </>
  );
}
