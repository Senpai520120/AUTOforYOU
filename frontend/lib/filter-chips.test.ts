import { describe, expect, it } from 'vitest';
import { filterChips } from './filter-chips';
import { isIncompleteYear } from './local-filters';

const names = { make: (id: string) => ({ '1': 'BMW', '2': 'Audi' })[id] ?? id, model: 'X5', region: () => 'Київська', city: 'Бровари' };
const chips = (query: string) => filterChips(query, names);
const without = (query: string, id: string) => chips(query).find((chip) => chip.id === id)!.without;

describe('a year being typed', () => {
  it('is incomplete until it has four digits', () => {
    expect(['', '2', '20', '201', '2015'].map(isIncompleteYear)).toEqual([false, true, true, true, false]);
  });
});

describe('filter chips', () => {
  it('name the applied filters and ignore the sorting and the page', () => {
    const query = 'make_id=1&model_id=5&year_min=2015&price_max=9000&price_currency=USD&region=3&ordering=price&page=2';
    expect(chips(query).map((chip) => chip.text)).toEqual(['BMW', 'X5', 'Київська', 'Рік від 2015', 'Ціна до 9000 USD']);
  });

  it('removing a make takes its model too and drops the page', () => {
    expect(without('make_id=1&model_id=5&year_min=2015&page=3', 'make_id-1')).toBe('year_min=2015');
  });

  it('removing one of two makes keeps the other', () => {
    expect(without('make_id=1,2', 'make_id-1')).toBe('make_id=2');
  });

  it('removing the city takes the radius, removing the radius keeps the city', () => {
    expect(without('city=7&radius_km=50', 'city')).toBe('');
    expect(without('city=7&radius_km=50', 'radius_km')).toBe('city=7');
  });
});
