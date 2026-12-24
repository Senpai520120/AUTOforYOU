/**
 * Engine volume of private ads (9.65): people type and read litres, the API keeps whole cm³ (`engine_cc`).
 * The limits and the rule are the ones of local_listings/validators.py.
 */
const ENGINE_CC_MIN = 500;
const ENGINE_CC_MAX = 10_000;

export const ENGINE_VOLUME_ERROR = "Вкажіть об'єм двигуна в літрах від 0,5 до 10, наприклад 1,6.";

/** 1598 → «1,6». Rounded from whole hundreds: toFixed() alone turns 1450 into «1,4». */
export function formatLitres(cc: number): string {
  return (Math.round(cc / 100) / 10).toFixed(1).replace('.', ',');
}

/** «1,6» and «1.6» are litres, a number as big as «1598» is already cm³. NaN — not a number. */
export function parseEngineVolume(text: string): number {
  const typed = text.replace(/\s|л\.?$/g, '').replace(',', '.');
  const value = typed ? Number(typed) : NaN;
  return Math.round(value >= ENGINE_CC_MIN ? value : value * 1000);
}

/** Choices of the volume select, in cm³. */
export const ENGINE_VOLUME_POPULAR = [1200, 1400, 1500, 1600, 2000, 2500, 3000, 3500];
export const ENGINE_VOLUME_ALL = Array.from(
  { length: (ENGINE_CC_MAX - ENGINE_CC_MIN) / 100 + 1 }, (_, i) => ENGINE_CC_MIN + i * 100);

export const isEngineVolume = (cc: number) => cc >= ENGINE_CC_MIN && cc <= ENGINE_CC_MAX;

/**
 * A text field of the volume: `cc` is what goes to the API, `text` is what the person sees. An exact value
 * (1598 from the VIN or an old ad) keeps its cm³ until the text is changed.
 */
export interface EngineVolume { text: string; cc: number | null }

export const volumeOfCc = (cc: number | string | null | undefined): EngineVolume =>
  Number(cc) > 0 ? { text: formatLitres(Number(cc)), cc: Number(cc) } : { text: '', cc: null };

export const volumeOfText = (text: string): EngineVolume =>
  ({ text, cc: text.trim() ? parseEngineVolume(text) : null });

/**
 * A bound of the catalog filter. Litres are read as the card shows them: «1,6» takes everything shown as 1,6
 * (1550–1649 cm³), the same as the text search does.
 */
export function volumeBound(text: string, bound: 'min' | 'max'): EngineVolume {
  const { cc } = volumeOfText(text);
  if (cc === null || Number.isNaN(cc)) return { text, cc };
  const typedInLitres = parseEngineVolume(text) !== Number(text.replace(',', '.'));
  if (!typedInLitres) return { text, cc };
  return { text, cc: bound === 'min' ? cc - 50 : cc + 49 };
}
