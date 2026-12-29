import { expect, it } from 'vitest';
import { COUNTED_FILTER_KEYS, countActiveFilters } from './local-filters';
import { lotFiltersFromUrl } from './lot-filters';

const count = (params: Record<string, string | string[] | null>) => countActiveFilters((key) => params[key]);

it('the counter of the catalogue counts what narrows the choice', () => {
  expect(count({})).toBe(0);
  expect(count({ make: 'BMW', year_min: '2015', color: '' })).toBe(2);
  expect(count({ make: ['BMW', 'Audi'], model: [''], city: null, fuel_type: [] })).toBe(1);
  expect(count({ page: '3', ordering: 'price', radius: '50' })).toBe(0);
  expect(new Set(COUNTED_FILTER_KEYS).size).toBe(COUNTED_FILTER_KEYS.length);
});

const lot = (query: string) => lotFiltersFromUrl(new URLSearchParams(query));

it('a lot subscription keeps the filters of the address', () => {
  expect(lot('make=BMW&model= X5 &page=2&search=')).toEqual({ make: 'BMW', model: 'X5' });
  expect(lot('utm_source=x&ordering=price')).toEqual({});
  expect(lot('currency=EUR')).toEqual({});
});

it('a price without a currency means dollars', () => {
  expect(lot('min_price=5000')).toEqual({ min_price: '5000', currency: 'USD' });
  expect(lot('max_price=9000')).toEqual({ max_price: '9000', currency: 'USD' });
  expect(lot('max_price=9000&currency=EUR')).toEqual({ max_price: '9000', currency: 'EUR' });
  expect(lot('make=BMW')).toEqual({ make: 'BMW' });
});
