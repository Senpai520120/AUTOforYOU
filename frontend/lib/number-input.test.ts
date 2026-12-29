import { describe, expect, it } from 'vitest';
import { editableNumber, normalizeNumber, numberError, numberFormatError } from './number-input';
import { plain } from './testing/text';

it.each([
  ['12 500', '12500'], ['12\u00a0500,5', '12500.5'], ['1,6', '1.6'], ['-5', '-5'], [' 7 ', '7'], ['', ''],
  // Not a number: comes back as typed, so that the check still refuses it.
  [' 1,2,3 ', '1,2,3'], ['abc 1', 'abc 1'], ['5км', '5км'], ['.5', '.5'], ['5.', '5.'],
])('typed «%s»', (typed, value) => expect(normalizeNumber(typed)).toBe(value));

it.each([['600.00', '600'], ['600.50', '600.50'], [600, '600'], ['1000', '1000'], ['1.05', '1.05'], [null, ''], [undefined, '']])(
  'a number of the API %s is edited as «%s»', (value, shown) => expect(editableNumber(value)).toBe(shown));

describe('what is wrong with a number', () => {
  const NOT_A_NUMBER = 'Вкажіть число цифрами, наприклад 12 500.';
  it.each([
    ['', false, ''], ['  ', false, ''], ['12,55', false, ''], ['12,555', false, 'Після коми не більше двох цифр, тисячі відділяйте пробілом.'],
    ['12.500', false, 'Після коми не більше двох цифр, тисячі відділяйте пробілом.'],
    ['12,5', true, 'Вкажіть ціле число без коми, тисячі можна відділяти пробілом.'], ['12 500', true, ''], ['тисяча', false, NOT_A_NUMBER],
    ['12x', true, NOT_A_NUMBER], ['x12', false, NOT_A_NUMBER],
  ])('«%s», whole only: %s', (text, whole, error) => expect(numberFormatError(text, whole)).toBe(error));

  it('decimals are fine unless whole numbers are asked for', () => expect(numberFormatError('1,5')).toBe(''));

  it('the limits themselves are allowed', () => {
    const rules = { min: 1000, max: 5000 };
    expect(numberError('1 000', rules)).toBe('');
    expect(numberError('5000', rules)).toBe('');
    expect(plain(numberError('999', rules))).toBe('Значення не може бути меншим за 1 000.');
    expect(plain(numberError('5001', rules))).toBe('Значення не може бути більшим за 5 000.');
  });

  it('format first, limits after, empty is not an error', () => {
    expect(numberError('abc', { min: 1 })).toBe(NOT_A_NUMBER);
    expect(numberError('0,5', { integer: true, min: 1 })).toContain('ціле число');
    expect(numberError('', { min: 1 })).toBe('');
    expect(numberError('-7', {})).toBe('');
    expect(numberError('0', { min: 0 })).toBe('');
    expect(numberError('1', { max: 0 })).not.toBe('');
  });
});
