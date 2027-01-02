/** What the master's profile wizard sends and shows, without the screen. */
import { editableNumber } from './number-input';
import type { MyProfile, MyProfilePatch, PriceCurrency, ProfileField } from './services';

export const MASTER_STEPS = ['Послуги', 'Місто', 'Про себе', 'Перевірка'] as const;

export const MASTER_FIELDS: Record<ProfileField, { label: string; step: number }> = {
  services: { label: 'спеціальність', step: 0 },
  city: { label: 'місто', step: 1 },
  kind: { label: 'тип (майстер чи СТО)', step: 2 },
  display_name: { label: 'ім’я або назва', step: 2 },
};

export type Offers = Record<number, { price_from: string; currency: PriceCurrency }>;

export const offersOf = (profile: MyProfile): Offers => Object.fromEntries(
  profile.services.map((s) => [s.category, { price_from: editableNumber(s.price_from), currency: s.currency }]));

/** A profile without a name starts with the name of the account. */
export function withAccountName(
  profile: MyProfile, account: { first_name?: string; last_name?: string } | null,
): MyProfile {
  if (profile.display_name) return profile;
  const name = [account?.first_name, account?.last_name].filter(Boolean).join(' ').slice(0, 100);
  return { ...profile, display_name: name };
}

/** The fields a step saves; null — the step has nothing to save. */
export function stepPatch(step: number, form: MyProfile, offers: Offers): MyProfilePatch | null {
  if (step === 0) {
    return {
      services: Object.entries(offers).map(([category, o]) => ({
        category: Number(category), price_from: o.price_from || null, currency: o.currency,
      })),
    };
  }
  if (step === 1) return { city: form.city };
  if (step === 2) {
    const { display_name, kind, phone, address, schedule, description, works_on_site } = form;
    return { display_name, kind, phone, address, schedule, description, works_on_site };
  }
  return null;
}

export function hasUnsaved(step: number, saved: MyProfile, form: MyProfile, offers: Offers): boolean {
  return JSON.stringify(stepPatch(step, form, offers)) !== JSON.stringify(stepPatch(step, saved, offersOf(saved)));
}
