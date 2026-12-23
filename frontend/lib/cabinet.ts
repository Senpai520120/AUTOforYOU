import type { AccountType } from './types';

/**
 * Order and folding of the cabinet groups by the self-declared account types. It is a view only:
 * no access depends on it (lib/sections.ts decides which links exist at all).
 */
export type CabinetGroupId = 'work' | 'import' | 'ua' | 'services' | 'repair' | 'account';

const DEFAULT_ORDER: CabinetGroupId[] = ['work', 'import', 'ua', 'services', 'repair', 'account'];

/** In the order the groups follow each other when several types are chosen. */
const TYPE_GROUPS: [AccountType, CabinetGroupId][] = [['master', 'services'], ['dealer', 'ua'], ['importer', 'import']];

export function cabinetGroupOrder(types: readonly AccountType[]): CabinetGroupId[] {
  const chosen = TYPE_GROUPS.filter(([type]) => types.includes(type)).map(([, group]) => group);
  // The staff queue stays above everything; the rest of the chosen groups follow it.
  return ['work', ...chosen, ...DEFAULT_ORDER.filter(id => id !== 'work' && !chosen.includes(id))];
}

/** An item without `forTypes` is for everybody. No chosen type reads as a private person. */
export function isForAccountTypes(forTypes: readonly AccountType[] | undefined, types: readonly AccountType[]): boolean {
  const own: readonly AccountType[] = types.length ? types : ['private'];
  return !forTypes || forTypes.some(type => own.includes(type));
}
