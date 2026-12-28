import { describe, expect, it } from 'vitest';
import { DEFAULT_COUNTRY, PHONE_COUNTRIES, phoneError, phoneText, phoneValue, readPhone } from './phone';

const country = (code: string) => PHONE_COUNTRIES.find((c) => c.code === code)!;
const value = (text: string, from = DEFAULT_COUNTRY) => phoneValue(readPhone(text, from));

it('the form starts with Ukraine', () => expect(DEFAULT_COUNTRY.code).toBe('380'));

it.each(['0671234567', '671234567', '067 123-45-67', '+380 67 123 45 67', '380671234567', '(+380) 671234567', '00380671234567', ' +380671234567', '+3800671234567'])(
  'every usual spelling of one number: %s', (text) => expect(value(text)).toBe('+380671234567'));

it('a pasted code switches the country, a local number does not', () => {
  expect(readPhone('+48 512 345 678').country.code).toBe('48');
  expect(readPhone('0048512345678').country.code).toBe('48');
  expect(value('+48 512 345 678')).toBe('+48512345678');
  expect(readPhone('512345678', country('48')).country.code).toBe('48');
  expect(value('512345678', country('48'))).toBe('+48512345678');
});

it('digits that only look like the country code are a part of the number', () => {
  // Nine digits are a whole number in Ukraine, the code in front of them is not repeated.
  expect(value('380123456')).toBe('+380380123456');
  // One digit too many, but with the code taken off there would be too few.
  expect(readPhone('3801234567').digits).toBe('3801234567');
});

it('a code that is not in the list is said, not guessed', () => {
  const state = readPhone('+999 12');
  expect(state).toMatchObject({ digits: '99912', codeUnknown: true });
  expect(phoneText(state)).toBe('+99912');
  expect(phoneValue(state)).toBe('+99912');
  expect(phoneError('+99912')).toBe('Оберіть код країни зі списку зліва.');
});

it('typing: a single zero waits, the second digit removes it', () => {
  expect(readPhone('0').digits).toBe('0');
  expect(readPhone('06').digits).toBe('6');
  expect(readPhone('')).toMatchObject({ digits: '', codeUnknown: false });
  expect(value('')).toBe('');
});

it('the zero belongs to the number where the country keeps it', () => {
  const italy = PHONE_COUNTRIES.find((c) => !c.trunkZero)!;
  expect(readPhone('0612345678', italy).digits).toBe('0612345678');
});

it('digits are shown in groups, extra ones stay visible', () => {
  expect(phoneText(readPhone('0671234567'))).toBe('67 123 45 67');
  expect(phoneText(readPhone('06712'))).toBe('67 12');
  expect(phoneText(readPhone('067'))).toBe('67');
  expect(phoneText(readPhone(''))).toBe('');
  expect(phoneText({ country: DEFAULT_COUNTRY, digits: '6712345678', codeUnknown: false })).toBe('67 123 45 678');
});

describe('what is wrong', () => {
  it.each([
    ['', ''], ['0671234567', ''], ['067123456', 'Додайте ще 1 цифру.'], ['06712345', 'Додайте ще 2 цифри.'], ['0671', 'Додайте ще 6 цифр.'],
    ['+38067123456789', 'Приберіть зайве: 2 цифри.'], ['0', 'Після +380 номер не починається з нуля.'],
  ])('«%s» → «%s»', (text, error) => expect(phoneError(text)).toBe(error));
});

it('every country of the list can be read back from its own number', () => {
  for (const c of PHONE_COUNTRIES) {
    const text = `+${c.code}${'5'.repeat(c.min)}`;
    expect(value(text), c.code).toBe(text);
    expect(phoneError(text), c.code).toBe('');
    expect(c.min, c.code).toBeLessThanOrEqual(c.max);
  }
});
