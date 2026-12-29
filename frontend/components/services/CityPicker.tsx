'use client';
import { useCallback, useEffect, useState } from 'react';
import { servicesApi } from '@/api/services';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';

const SEARCH_DELAY_MS = 300;

type City = { id: number; name: string; district_name: string };

interface Props {
  initialRegion?: number | null;
  city: number | null;
  cityName: string;
  onChange: (city: number | null, name: string) => void;
}

/** Region, a search by name and the settlement itself. */
export default function CityPicker({ initialRegion = null, city, cityName, onChange }: Props) {
  const [regions, setRegions] = useState<{ id: number; name: string }[]>([]);
  const [region, setRegion] = useState<number | null>(initialRegion);
  const [query, setQuery] = useState('');
  const [cities, setCities] = useState<City[]>([]);
  const [regionsFailed, setRegionsFailed] = useState(false);
  const [citiesFailed, setCitiesFailed] = useState(false);

  const loadRegions = useCallback(() => {
    servicesApi.regions()
      .then(list => { setRegions(list); setRegionsFailed(false); })
      .catch(() => setRegionsFailed(true));
  }, []);
  useEffect(() => { loadRegions(); }, [loadRegions]);

  useEffect(() => {
    if (!region) return;
    let alive = true;
    const load = () => servicesApi.cities(region, query.trim())
      .then(list => { if (alive) { setCities(list); setCitiesFailed(false); } })
      .catch(() => { if (alive) setCitiesFailed(true); });
    // One request per pause in typing: a request per letter runs into the request limit.
    const timer = setTimeout(load, query ? SEARCH_DELAY_MS : 0);
    return () => { alive = false; clearTimeout(timer); };
  }, [region, query]);

  // The chosen city may be outside the current search result: keep it selectable.
  const known = cities.some(c => c.id === city);

  return (
    <>
      <label className="block">
        <span className={FIELD_LABEL_CLASS}>Область</span>
        <select value={region ?? ''} className={FIELD_CLASS}
          onChange={e => { setRegion(Number(e.target.value) || null); setCities([]); onChange(null, ''); }}>
          <option value="">Оберіть область</option>
          {regions.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}
        </select>
      </label>
      {region && (
        <>
          <label className="block">
            <span className={FIELD_LABEL_CLASS}>Пошук населеного пункту</span>
            <input value={query} onChange={e => setQuery(e.target.value)} className={FIELD_CLASS} />
          </label>
          <label className="block">
            <span className={FIELD_LABEL_CLASS}>Місто</span>
            <select value={city ?? ''} className={FIELD_CLASS}
              onChange={e => {
                const id = Number(e.target.value) || null;
                onChange(id, cities.find(c => c.id === id)?.name ?? '');
              }}>
              <option value="">Оберіть місто</option>
              {city && !known && <option value={city}>{cityName}</option>}
              {cities.map(c => (
                <option key={c.id} value={c.id}>{c.name}{c.district_name ? ` (${c.district_name})` : ''}</option>
              ))}
            </select>
          </label>
        </>
      )}
      {regionsFailed && (
        <p role="alert" className="text-sm text-destructive">
          Не вдалося завантажити список областей.{' '}
          <button type="button" onClick={loadRegions} className="min-h-11 underline">Спробувати ще раз</button>
        </p>
      )}
      {citiesFailed && <p role="alert" className="text-sm text-destructive">Не вдалося завантажити список міст.</p>}
    </>
  );
}
