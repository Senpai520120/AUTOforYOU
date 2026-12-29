/**
 * Check of the return address (?next=, notification links) — protection against open-redirect.
 *
 * Only a relative path of the site is allowed: it starts with «/», but not with «//» and not with «/\»
 * (the browser treats both as the address of another host). The rest — fallback.
 */
export function safeNext(value: string | null | undefined, fallback = '/me'): string {
  if (!value) return fallback;
  if (!/^\/(?![\/\\])/.test(value)) return fallback;
  // Control characters (tab, line break) are stripped by the browser from the URL — after that «/\t/evil»
  // becomes «//evil».
  if (/[\u0000-\u001f\u007f]/.test(value)) return fallback;
  return value;
}
