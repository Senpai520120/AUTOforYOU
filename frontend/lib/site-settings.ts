import { notFound } from 'next/navigation';
import { ApiUnavailableError, serverGet } from '@/lib/server-api';
import type { SiteSettings } from '@/lib/types';

export { supportContact } from '@/lib/support-contact';

/** Єдиний revalidate для налаштувань: різні значення давали б різні ключі й кілька запитів за рендер. */
const SETTINGS_REVALIDATE = 60;

/**
 * Публічні налаштування сайту. null — API недоступне (сторінка показує «не заповнено»).
 * Параметр лишився для сумісності викликів і ігнорується (задача 10.16: один запит на сторінку,
 * дедуплікація в serverGet через React.cache).
 */
export async function getSiteSettings(revalidate?: number): Promise<SiteSettings | null> {
  void revalidate;
  return serverGet<SiteSettings>('/api/v1/site-settings/', SETTINGS_REVALIDATE);
}

export type ModuleName = 'lots' | 'b2b' | 'dealers' | 'shipments' | 'services' | 'service_feed' | 'service_booking'
  | 'buy_vs_import' | 'mvs_registry';

/**
 * Чи увімкнено замороженій модуль. Недоступність налаштувань = «вимкнено»:
 * сторінка модуля не має розкриватись, якщо API не відповіло.
 */
export async function isModuleEnabled(name: ModuleName, revalidate = 60): Promise<boolean> {
  const s = await getSiteSettings(revalidate);
  return s?.[`${name}_enabled`] === true;
}

/** Для layout замороженого модуля: вимкнено → 404; налаштування не отримано → сторінка помилки, розділ закритий. */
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

/** «ФОП Іваненко І. І.» / «ТОВ «Назва»»; порожній рядок, якщо назви немає. */
export function ownerTitle(s: SiteSettings | null): string {
  if (!s?.owner_legal_name) return '';
  return [FORM_LABEL[s.owner_legal_form] ?? '', s.owner_legal_name].filter(Boolean).join(' ');
}

/** 2026-10-01 → 01.10.2026. */
export function formatDocDate(iso: string | null | undefined): string {
  if (!iso) return '';
  const [y, m, d] = iso.split('-');
  return y && m && d ? `${d}.${m}.${y}` : iso;
}

/** Email для звернень щодо ПДн: privacy_email, інакше support_email. */
export function privacyContact(s: SiteSettings | null): string {
  return s?.privacy_email || s?.support_email || '';
}

/** Фраза-застереження про партнера; з іменем, якщо воно задане в налаштуваннях (задача 10.8). */
export function partnerPhrase(name?: string | null): string {
  const n = name?.trim();
  return n ? `Послугу пригону надає партнер ${n}, а не AUTOforYOU` : 'Послугу пригону надає партнер, а не AUTOforYOU';
}

/** 9.71: особисті діалоги з майстрами не залежать від C2C. */
export function directMastersOpen(s: SiteSettings | null | undefined): boolean {
  return s?.direct_messages_enabled === true && s.services_enabled === true;
}
