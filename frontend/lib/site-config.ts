import { serverFind, serverGet } from '@/lib/server-api';
import { getSiteSettings } from '@/lib/site-settings';

/** Public settings and limits (task 6.4). null — API unavailable. */
export async function getSiteConfig() {
  return getSiteSettings();
}

/** The paid promotion service from GET /api/v1/local/tariffs/ (without the section — null, a failed request — undefined). */
export interface PromotionTariff {
  id: number;
  code: string;
  name: string;
  type: string;
  price: string;
  currency: string;
  duration_days: number;
  description: string;
}

export async function getPromotionTariffs(revalidate = 0): Promise<PromotionTariff[] | null | undefined> {
  try {
    return await serverFind<PromotionTariff[]>('/api/v1/local/tariffs/', revalidate);
  } catch {
    return undefined;
  }
}

/** Shown next to calculated totals when the admin text is empty or unavailable (13.5). */
export const DEMO_NOTE_FALLBACK = 'Розрахунок орієнтовний; точну суму підтвердить менеджер';

/**
 * Note for calculated totals while some tariffs are unverified (2.6, 13.5): the admin's `demo_banner` text.
 * null means the tariffs are verified or the API is down.
 */
export async function getDemoNote(revalidate = 60): Promise<string | null> {
  const data = await serverGet<{ is_demo?: boolean; demo_banner?: { text?: string } }>('/api/v1/pricing/rates/', revalidate);
  return data?.is_demo === true ? data.demo_banner?.text?.trim() || DEMO_NOTE_FALLBACK : null;
}
