import { StrictMode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, renderHook } from './testing/hook';

const route = vi.hoisted(() => ({ path: '/me/profile' }));
vi.mock('next/navigation', () => ({ usePathname: () => route.path }));

import { setFlash } from './deletion';
import { useFlash } from './use-flash';

let stop: (() => Promise<void>) | undefined;
beforeEach(() => { route.path = '/me/profile'; window.sessionStorage.clear(); });
afterEach(async () => { await stop?.(); stop = undefined; });

/** `go` renders the layout on another address, as a client navigation does. */
async function mount() {
  const hook = await renderHook(useFlash, undefined, (children) => <StrictMode>{children}</StrictMode>);
  stop = hook.unmount;
  const go = async (path: string) => { route.path = path; await hook.render(undefined); };
  return { text: () => hook.current().text, dismiss: () => act(async () => { hook.current().dismiss(); }), go };
}

describe('the one-time message', () => {
  it('appears on the page it was left for, once', async () => {
    const flash = await mount();
    expect(flash.text()).toBe('');
    setFlash('Зміни збережено');
    await flash.go('/me');
    expect(flash.text()).toBe('Зміни збережено');
    await flash.go('/me/deals');
    expect(flash.text()).toBe('');
    await flash.go('/me');
    expect(flash.text()).toBe('');
  });
  it('is shown after a full reload and not after the next one', async () => {
    setFlash('Видалення заплановано');
    expect((await mount()).text()).toBe('Видалення заплановано');
    await stop!();
    expect((await mount()).text()).toBe('');
  });
  it('can be closed', async () => {
    setFlash('Готово');
    const flash = await mount();
    await flash.dismiss();
    expect(flash.text()).toBe('');
  });
});
