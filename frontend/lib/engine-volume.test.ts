import { describe, expect, it } from 'vitest';
import {
  ENGINE_VOLUME_ALL, ENGINE_VOLUME_POPULAR, formatLitres, isEngineVolume, parseEngineVolume, volumeBound, volumeOfCc, volumeOfText,
} from './engine-volume';

it.each([[1598, '1,6'], [1450, '1,5'], [1449, '1,4'], [2000, '2,0'], [10000, '10,0'], [500, '0,5']])(
  '%s cm³ is shown as %s', (cc, litres) => expect(formatLitres(cc)).toBe(litres));

it.each([
  ['1,6', 1600], ['1.6', 1600], [' 2 ', 2000], ['1,6 л', 1600], ['1,6л.', 1600], ['1598', 1598], ['1 598', 1598], ['500', 500], ['499', 499000],
  ['1,998', 1998],
])('typed «%s»', (typed, cc) => expect(parseEngineVolume(typed)).toBe(cc));

it.each(['', 'abc', '1,6 літра', 'л'])('«%s» is not a volume', (typed) => expect(parseEngineVolume(typed)).toBeNaN());

it('the limits of the server are allowed, one more is not', () => {
  expect([499, 500, 10000, 10001].map(isEngineVolume)).toEqual([false, true, true, false]);
});

it('the choices go from 0.5 to 10 litres by 0.1 and hold every popular one', () => {
  expect(ENGINE_VOLUME_ALL[0]).toBe(500);
  expect(ENGINE_VOLUME_ALL[1]).toBe(600);
  expect(ENGINE_VOLUME_ALL.at(-1)).toBe(10000);
  expect(ENGINE_VOLUME_ALL).toHaveLength(96);
  expect(ENGINE_VOLUME_POPULAR.length).toBeGreaterThan(0);
  expect(ENGINE_VOLUME_POPULAR.filter((cc) => !ENGINE_VOLUME_ALL.includes(cc))).toEqual([]);
});

it('a stored volume keeps its exact cm³, an empty one stays empty', () => {
  expect(volumeOfCc(1598)).toEqual({ text: '1,6', cc: 1598 });
  expect(volumeOfCc('1998')).toEqual({ text: '2,0', cc: 1998 });
  for (const nothing of [0, null, undefined, '']) expect(volumeOfCc(nothing)).toEqual({ text: '', cc: null });
  expect(volumeOfText('1,6')).toEqual({ text: '1,6', cc: 1600 });
  expect(volumeOfText('  ')).toEqual({ text: '  ', cc: null });
});

describe('a bound of the filter', () => {
  it('litres take everything that is shown with this number', () => {
    const [min, max] = [volumeBound('1,6', 'min').cc!, volumeBound('1,6', 'max').cc!];
    expect([formatLitres(min), formatLitres(max)]).toEqual(['1,6', '1,6']);
    expect([formatLitres(min - 1), formatLitres(max + 1)]).toEqual(['1,5', '1,7']);
  });
  it('exact cm³ stay exact; empty and wrong text pass through', () => {
    expect(volumeBound('1598', 'min')).toEqual({ text: '1598', cc: 1598 });
    expect(volumeBound('1598', 'max')).toEqual({ text: '1598', cc: 1598 });
    expect(volumeBound('', 'min')).toEqual({ text: '', cc: null });
    expect(volumeBound('abc', 'max')).toEqual({ text: 'abc', cc: NaN });
  });
});
