import { notFound } from 'next/navigation';
import { ApiUnavailableError, serverGet } from '@/lib/server-api';
import type { SiteSettings } from '@/lib/types';

export { supportContact } from '@/lib/support-contact';

/**
 * A single revalidate for the settings: different values would give different keys and several requests per
 * render.
 */
const SETTINGS_REVALIDATE = 60;

/**
 * Public site settings. null — API unavailable (the page shows «не заповнено»).
 * The parameter remains for the compatibility of calls and is ignored (task 10.16: one request per page,
 * deduplication in serverGet via React.cache).
 */
export async function getSiteSettings(revalidate?: number): Promise<SiteSettings | null> {
  void revalidate;
  return serverGet<SiteSettings>('/api/v1/site-settings/', SETTINGS_REVALIDATE);
}

export type ModuleName = 'lots' | 'b2b' | 'dealers' | 'shipments' | 'services' | 'service_feed' | 'service_booking'
  | 'buy_vs_import' | 'mvs_registry';

/**
 * Whether a frozen module is enabled. Settings unavailable = disabled:
 * the module's page must not be revealed if the API did not respond.
 */
export async function isModuleEnabled(name: ModuleName, revalidate = 60): Promise<boolean> {
  const s = await getSiteSettings(revalidate);
  return s?.[`${name}_enabled`] === true;
}

/**
 * For the layout of a frozen module: disabled → 404; settings not received → an error page, the section
 * closed.
 */
export async function requireModule(name: ModuleName): Promise<void> {
  if (!(await isModuleEnabled(name))) await notFoundOrDown();
}

/** For a page that the settings close: 404, or the error page when the settings themselves did not load. */
export async function notFoundOrDown(): Promise<never> {
  if ((await getSiteSettings()) === null) throw new ApiUnavailableError();
  notFound();
}

export const OWNER_NOT_CONFIGURED = 'Реквізити власника ще не заповнені адміністратором';
export const NOT_FILLED = 'не заповнено';

const FORM_LABEL: Record<string, string> = { fop: 'ФОП', tov: 'ТОВ', other: '' };

/** «ФОП Іваненко І. І.» / «ТОВ «Назва»»; an empty string if there is no name. */
export function ownerTitle(s: SiteSettings | null): string {
  if (!s?.owner_legal_name) return '';
  return [FORM_LABEL[s.owner_legal_form] ?? '', s.owner_legal_name].filter(Boolean).join(' ');
}

/** Email for personal-data requests: privacy_email, otherwise support_email. */
export function privacyContact(s: SiteSettings | null): string {
  return s?.privacy_email || s?.support_email || '';
}

/** The warning phrase about the partner; with the name if it is set in the settings (task 10.8). */
export function partnerPhrase(name?: string | null): string {
  const n = name?.trim();
  return n ? `Послугу пригону надає партнер ${n}, а не AUTOforYOU` : 'Послугу пригону надає партнер, а не AUTOforYOU';
}

/** 9.71: personal dialogs with masters do not depend on C2C. */
export function directMastersOpen(s: SiteSettings | null | undefined): boolean {
  return s?.direct_messages_enabled === true && s.services_enabled === true;
}
