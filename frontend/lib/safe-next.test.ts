import { expect, it } from 'vitest';
import { safeNext } from './safe-next';

it.each(['/', '/me', '/ua?page=2#top', '/local/5/edit'])('a path of the site is kept: %s', (path) => expect(safeNext(path)).toBe(path));

it.each([
  'https://evil.example', '//evil.example', '/\\evil.example', 'evil', 'javascript:alert(1)', '/\t/evil.example', '/\n/evil.example',
  '/a\u0000', '/a\u001f', '/a\u007f', ' /me', '', null, undefined,
])('anything else leads to the cabinet: %j', (value) => expect(safeNext(value)).toBe('/me'));

it('the caller may choose another place', () => {
  expect(safeNext('//evil.example', '/ua')).toBe('/ua');
  expect(safeNext(null, '/ua')).toBe('/ua');
  expect(safeNext('/a b')).toBe('/a b');
});
