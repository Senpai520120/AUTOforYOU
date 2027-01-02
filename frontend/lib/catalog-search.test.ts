import { describe, expect, it } from 'vitest';
import { findItem, searchSuggestions, suggest, typedMake } from './catalog-search';
import type { CatalogItem } from './types';

const item = (id: number, name: string, aliases: string[] = []): CatalogItem => ({ id, name, aliases });
const makes = [
  item(1, 'Alfa Romeo', ['альфаромео']),
  item(2, 'BMW', ['бмв']),
  item(3, 'Renault', ['рено']),
  item(4, 'Volkswagen', ['vw', 'фольксваген']),
];
const names = (items: CatalogItem[]) => items.map((i) => i.name);

describe('suggest', () => {
  it('offers everything in the catalogue order for an empty text', () => {
    expect(names(suggest(makes, ' '))).toEqual(['Alfa Romeo', 'BMW', 'Renault', 'Volkswagen']);
  });

  it('finds a make by the start of a Cyrillic spelling, in any case', () => {
    expect(names(suggest(makes, 'Бм'))).toEqual(['BMW']);
    expect(names(suggest(makes, 'bm'))).toEqual(['BMW']);
  });

  it('puts prefix matches before matches inside a name', () => {
    expect(names(suggest(makes, 'r'))[0]).toBe('Renault');
    expect(names(suggest(makes, 'r'))).toContain('Alfa Romeo');
  });

  it('puts the exact name first, so Enter cannot replace it with a longer one', () => {
    const models = [item(1, 'Golf Plus'), item(2, 'Golf')];
    expect(names(suggest(models, 'golf'))).toEqual(['Golf', 'Golf Plus']);
  });

  it('offers nothing for what is not in the catalogue', () => {
    expect(suggest(makes, 'zzz')).toEqual([]);
  });
});

describe('the general search', () => {
  it('recognises a finished make, by an alias and of two words', () => {
    expect(findItem(makes, 'VW')?.id).toBe(4);
    expect(typedMake(makes, 'alfa romeo gi')).toEqual({ make: makes[0], rest: 'gi' });
    expect(typedMake(makes, 'renault')).toBeUndefined();
  });

  it('suggests makes, then the models of the typed make', () => {
    const models = [item(10, 'Golf'), item(11, 'Passat')];
    expect(searchSuggestions(makes, [], '')).toEqual([]);
    expect(searchSuggestions(makes, [], 'фоль')).toEqual(['Volkswagen']);
    expect(searchSuggestions(makes, models, 'фольксваген pa')).toEqual(['Volkswagen Passat']);
  });
});
