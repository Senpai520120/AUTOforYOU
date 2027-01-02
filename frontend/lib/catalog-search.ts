/** Matching of what is typed against the vehicle catalogue: names and other spellings («бм» → BMW). */
import type { CatalogItem } from './types';

/** No case and no spaces, the comparison form of the catalogue's aliases. */
export const normalize = (text: string) => text.replace(/\s+/g, '').toLocaleLowerCase('uk');

const keysOf = (item: CatalogItem) => [normalize(item.name), ...item.aliases];

export function findItem(items: CatalogItem[], text: string): CatalogItem | undefined {
  const key = normalize(text);
  return key ? items.find((i) => keysOf(i).includes(key)) : undefined;
}

/** Everything for an empty text, in the catalogue order; else the exact match, prefix matches, other matches. */
export function suggest(items: CatalogItem[], text: string): CatalogItem[] {
  const key = normalize(text);
  if (!key) return items;
  const rank = (item: CatalogItem) => {
    const keys = keysOf(item);
    if (keys.includes(key)) return 0;
    if (keys.some((k) => k.startsWith(key))) return 1;
    return keys.some((k) => k.includes(key)) ? 2 : 3;
  };
  return items.map((item) => ({ item, rank: rank(item) }))
    .filter((row) => row.rank < 3)
    .sort((a, b) => a.rank - b.rank)
    .map((row) => row.item);
}

/** The make a search text starts with («Skoda Oct» → Skoda, rest «Oct»): a space ends the make. */
export function typedMake(makes: CatalogItem[], text: string): { make: CatalogItem; rest: string } | undefined {
  const words = text.trimStart().split(' ');
  // the longest head first: «Alfa Romeo » is a make of two words
  for (let count = words.length - 1; count > 0; count -= 1) {
    const make = findItem(makes, words.slice(0, count).join(' '));
    if (make) return { make, rest: words.slice(count).join(' ') };
  }
  return undefined;
}

/** Suggestions of the general search: makes, then the models of the make already typed. */
export function searchSuggestions(makes: CatalogItem[], models: CatalogItem[], text: string): string[] {
  const typed = typedMake(makes, text);
  if (typed) return suggest(models, typed.rest).map((model) => `${typed.make.name} ${model.name}`);
  return text.trim() ? suggest(makes, text).map((make) => make.name) : [];
}
