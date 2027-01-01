import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  budgetFrom, daysAgo, formatDate, formatDateLong, formatDateTime, formatDuration, formatIsoDay, formatMoney,
  formatNumber, formatUah, formatUsd, kyivInputValue, timeAgo, accountName } from './format';
import { plain } from './testing/text';

describe('money', () => {
  it.each([
    [10000, '$10 000'], ['16267.7', '$16 267,70'], ['16267.00', '$16 267'], ['0.05', '$0,05'], [1234.567, '$1 234,57'],
  ])('dollars: %s', (value, shown) => expect(plain(formatUsd(value))).toBe(shown));

  it('whole dollars where cents do not matter', () => {
    expect(plain(formatUsd('16267.70', 0))).toBe('$16 268');
    expect(plain(formatUsd('16267.70', 1))).toBe('$16 267,7');
  });

  it('hryvnias', () => {
    expect(plain(formatUah('412500.00'))).toBe('412 500 грн');
    expect(plain(formatUah('412500.5'))).toBe('412 500,50 грн');
    expect(plain(formatUah('412500.5', 0))).toBe('412 501 грн');
  });

  it('a payment is shown in its own currency', () => {
    expect(plain(formatMoney('1500.00', 'UAH'))).toBe('1 500 грн');
    expect(plain(formatMoney('1500.00', 'USD'))).toBe('$1 500');
    expect(plain(formatMoney('1500.50', 'EUR'))).toBe('1 500,5 EUR');
  });

  it('numbers keep at most the asked decimals', () => {
    expect(plain(formatNumber('1234.5678'))).toBe('1 234,57');
    expect(plain(formatNumber('1234.5678', 3))).toBe('1 234,568');
    expect(plain(formatNumber(5, 2, 2))).toBe('5,00');
    expect(plain(formatNumber(5, 2))).toBe('5');
  });

  it.each([
    ['12345.67', '12346'], ['0.6', '1'], ['0.4', undefined], ['0', undefined], ['-5', undefined], ['', undefined], ['abc', undefined],
    ['Infinity', undefined],
  ])('budget from the total %s', (total, budget) => expect(budgetFrom(total)).toBe(budget));
});

describe('dates are shown in Kyiv time whatever the clock of the computer', () => {
  it('day, long day, day with time', () => {
    // 22:30 UTC is already the next day in Kyiv (summer +3, winter +2).
    expect(formatDate('2026-07-20T22:30:00Z')).toBe('21.07.2026');
    expect(plain(formatDateLong('2026-12-20T22:30:00Z'))).toBe('21 грудня 2026 р.');
    expect(formatDateTime('2026-12-20T22:30:00Z')).toBe('21.12.2026, 00:30');
    expect(kyivInputValue(new Date('2026-12-20T22:30:00Z'))).toBe('2026-12-21T00:30');
    expect(kyivInputValue(new Date('2026-07-20T10:05:00Z'))).toBe('2026-07-20T13:05');
  });

  it.each([['2026-12-21', '21.12.2026'], ['', ''], [null, ''], [undefined, ''], ['2026-12', '2026-12'], ['--', '--'], ['2026--05', '2026--05']])(
    'a plain day %s', (iso, shown) => expect(formatIsoDay(iso)).toBe(shown));
});

describe('time that has passed', () => {
  beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date('2026-12-21T12:00:00Z')); });
  afterEach(() => { vi.useRealTimers(); });
  const ago = (seconds: number) => new Date(Date.now() - seconds * 1000).toISOString();

  it.each([
    [0, 'щойно'], [59, 'щойно'], [60, '1 хв тому'], [3599, '59 хв тому'], [3600, '1 год тому'], [86399, '23 год тому'],
  ])('%s seconds ago', (seconds, shown) => expect(timeAgo(ago(seconds))).toBe(shown));

  it('a day and more is a date in Kyiv', () => {
    expect(plain(timeAgo(ago(86400)))).toBe('20 груд.');
    expect(plain(timeAgo('2026-10-11T22:30:00Z'))).toBe('12 жовт.');
  });

  it.each([
    ['2026-12-21T01:00:00Z', 'сьогодні'], ['2026-12-20T22:30:00Z', 'сьогодні'], ['2026-12-20T21:30:00Z', 'вчора'],
    ['2026-12-19T10:00:00Z', '2 дні тому'], ['2026-12-16T10:00:00Z', '5 днів тому'], ['2026-11-30T10:00:00Z', '21 день тому'],
    ['2026-12-25T10:00:00Z', 'сьогодні'],
  ])('calendar days since %s', (iso, shown) => expect(daysAgo(iso)).toBe(shown));
});

it.each([
  [45, '45 хв'], [59, '59 хв'], [60, '1 год 0 хв'], [185, '3 год 5 хв'], [47 * 60 + 59, '47 год 59 хв'], [48 * 60, '2 дн'], [100 * 60, '4 дн'],
])('a duration of %s minutes', (minutes, shown) => expect(formatDuration(minutes)).toBe(shown));

describe('accountName', () => {
  it('takes the name, then the email, then the account number', () => {
    expect([
      accountName({ id: 7, first_name: 'Ірина', email: 'i@example.com' }),
      accountName({ id: 7, first_name: '', email: 'i@example.com' }),
      accountName({ id: 7, first_name: '', email: null }),
    ]).toEqual(['Ірина', 'i@example.com', 'Користувач №7']);
  });
});
