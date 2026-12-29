import { describe, expect, it } from 'vitest';
import { renderHook } from './testing/hook';
import { useUnsavedWarning } from './use-unsaved-warning';

/** True when the browser would ask before leaving. */
const asks = () => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }));

describe('the warning about unsaved changes', () => {
  it('follows the flag and goes away with the form', async () => {
    const { current, unmount } = await renderHook(useUnsavedWarning, undefined);
    expect(asks()).toBe(false);
    current().current = true;
    expect(asks()).toBe(true);
    current().current = false;
    expect(asks()).toBe(false);
    current().current = true;
    await unmount();
    expect(asks()).toBe(false);
  });
});
