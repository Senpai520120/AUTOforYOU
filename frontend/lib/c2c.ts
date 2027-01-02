import { getShownSettings, getSiteSettings, notFoundOrDown } from '@/lib/site-settings';
import type { SiteSettings } from '@/lib/types';

export { C2C_CLOSED, type C2CFlags } from '@/lib/c2c-flags';
import { C2C_CLOSED, type C2CFlags } from '@/lib/c2c-flags';

/**
 * Flags from the site settings. An API unavailable = everything is off (closed by default).
 * A short revalidate: wave 2 is switched on by a backend variable, without rebuilding the front end.
 */
export async function getC2CFlags(): Promise<C2CFlags> {
  return flagsOf(await getSiteSettings());
}

/** For menus and the home page, never for access: see getShownSettings. */
export async function getShownC2CFlags(): Promise<C2CFlags> {
  return flagsOf(await getShownSettings());
}

function flagsOf(s: SiteSettings | null): C2CFlags {
  if (!s || s.c2c_enabled !== true) return C2C_CLOSED;
  const postingEnabled = s.c2c_public_posting_enabled === true;
  return {
    enabled: true,
    postingEnabled,
    paymentsEnabled: s.payments_enabled === true,
    social: postingEnabled,
  };
}

export async function isC2CEnabled(): Promise<boolean> {
  return (await getC2CFlags()).enabled;
}

/** For a page of the section: off is 404, settings that did not load are the error page. */
export async function requireC2C(): Promise<void> {
  if (!(await isC2CEnabled())) await notFoundOrDown();
}
