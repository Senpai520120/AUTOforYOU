'use client';
import type { ComponentProps } from 'react';
import { FIELD_CLASS } from '@/components/local/field-classes';
import { ENGINE_VOLUME_ALL, ENGINE_VOLUME_POPULAR, formatLitres } from '@/lib/engine-volume';

const label = (cc: number) => `${formatLitres(cc)} л`;

const options = (values: readonly number[]) => values.map(cc => <option key={cc} value={cc}>{label(cc)}</option>);

type Props = Omit<ComponentProps<'select'>, 'children'>;

/**
 * Engine volume picked in litres; the value of an option is whole cm³, as the API takes it. A volume that is not
 * in the list (1598 from a link or an ad) stays as an option of its own.
 */
export default function EngineVolumeSelect({ className = FIELD_CLASS, ...props }: Props) {
  const exact = Number(props.value ?? props.defaultValue);
  return (
    <select className={className} {...props}>
      <option value="">Оберіть об’єм</option>
      {exact > 0 && !ENGINE_VOLUME_ALL.includes(exact) && <option value={exact}>{`${label(exact)} (${exact} см³)`}</option>}
      <optgroup label="Популярні">{options(ENGINE_VOLUME_POPULAR)}</optgroup>
      <optgroup label="Усі об’єми">{options(ENGINE_VOLUME_ALL)}</optgroup>
    </select>
  );
}
