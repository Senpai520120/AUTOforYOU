/** Intl puts a non-breaking space between thousands; tests are easier to read with a plain one. */
export const plain = (text: string) => text.replace(/[\u00a0\u202f]/g, ' ');
