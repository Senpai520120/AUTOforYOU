import { describe, expect, it } from 'vitest';
import { hasUnsaved, offersOf, stepPatch, withAccountName } from './master-profile';
import type { MyProfile } from './services';

const empty: MyProfile = {
  id: 0, display_name: '', kind: '', phone: '', phone_locked: true, region: null, city: null, city_name: '',
  address: '', description: '', schedule: '', works_on_site: false, services: [], photos: [], works: [],
  missing: [], status: 'draft', moderation_comment: '', is_verified: false,
};

describe('the master profile wizard', () => {
  it('takes the name of the account only while the profile has none', () => {
    const account = { first_name: 'Олег', last_name: 'Коваль' };
    expect(withAccountName(empty, account).display_name).toBe('Олег Коваль');
    expect(withAccountName({ ...empty, display_name: 'СТО' }, account).display_name).toBe('СТО');
    expect(withAccountName(empty, null).display_name).toBe('');
  });

  it('saves only the fields of the step, an empty price as null', () => {
    const form = { ...empty, city: 5, display_name: 'Олег' };
    expect(stepPatch(0, form, { 3: { price_from: '', currency: 'UAH' } }))
      .toEqual({ services: [{ category: 3, price_from: null, currency: 'UAH' }] });
    expect(stepPatch(1, form, {})).toEqual({ city: 5 });
    expect(stepPatch(2, form, {})).not.toHaveProperty('city');
    expect(stepPatch(3, form, {})).toBeNull();
  });

  it('tells typed text from saved', () => {
    expect(hasUnsaved(2, empty, empty, offersOf(empty))).toBe(false);
    expect(hasUnsaved(2, empty, { ...empty, schedule: 'Пн–Сб' }, {})).toBe(true);
    expect(hasUnsaved(0, empty, empty, { 3: { price_from: '', currency: 'UAH' } })).toBe(true);
  });
});
