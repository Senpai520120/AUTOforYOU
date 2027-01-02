import { afterEach, describe, expect, it, vi } from 'vitest';
import { API_UNAVAILABLE_DIGEST } from './api-unavailable';
import { serverGet } from './server-api';
import { failIfSettingsUnknown, getShownSettings, isModuleEnabled } from './site-settings';

vi.mock('./server-api', async (original) => ({
  ...await original<typeof import('./server-api')>(), serverGet: vi.fn(),
}));

const answers = (value: unknown) => vi.mocked(serverGet).mockResolvedValue(value);

describe('settings that did not load are not «switched off»', () => {
  afterEach(() => vi.mocked(serverGet).mockReset());

  it('stops a closed page with «unavailable» only when the settings are unknown', async () => {
    answers(null);
    await expect(failIfSettingsUnknown()).rejects.toMatchObject({ digest: API_UNAVAILABLE_DIGEST });
    answers({ c2c_enabled: false });
    await expect(failIfSettingsUnknown()).resolves.toBeUndefined();
  });

  it('keeps the last answer for links while access stays closed', async () => {
    answers({ lots_enabled: true });
    await getShownSettings();
    answers(null);
    expect(await getShownSettings()).toEqual({ lots_enabled: true });
    expect(await isModuleEnabled('lots')).toBe(false);
  });
});
