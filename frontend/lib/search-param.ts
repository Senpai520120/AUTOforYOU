/** A query parameter of a server page, as `URLSearchParams.get` reads it: the first value or null. */
export type SearchParamsRecord = Record<string, string | string[] | undefined>;

export function firstParam(params: SearchParamsRecord, name: string): string | null {
  const value = params[name];
  return (Array.isArray(value) ? value[0] : value) ?? null;
}
