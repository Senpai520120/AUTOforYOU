import { expect, it } from 'vitest';
import { listingsCount, newRequestsCount, pluralUk } from './plural';

const FORMS = { one: 'день', few: 'дні', many: 'днів' };

it.each([
  [0, 'днів'], [1, 'день'], [2, 'дні'], [4, 'дні'], [5, 'днів'], [11, 'днів'], [12, 'днів'], [21, 'день'], [22, 'дні'], [111, 'днів'],
])('%s', (n, word) => expect(pluralUk(n, FORMS)).toBe(word));

it('fractions have a form of their own, or the form of many', () => {
  expect(pluralUk(1.5, { ...FORMS, other: 'дня' })).toBe('дня');
  expect(pluralUk(1.5, FORMS)).toBe('днів');
});

it('counters of ads and requests', () => {
  expect([1, 2, 5].map(listingsCount)).toEqual(['1 оголошення', '2 оголошення', '5 оголошень']);
  expect([1, 3, 5].map(newRequestsCount)).toEqual(['1 нова заявка', '3 нові заявки', '5 нових заявок']);
});
