import { hydrateRoot } from 'react-dom/client';
import { renderToString } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import CookieBanner from '@/components/ui/CookieBanner';
import { mockFetch } from './testing/api';
import { act } from './testing/hook';

/** The server HTML in a container, as the browser has it before the bundles run. */
function serverRender() {
  const container = document.createElement('div');
  container.innerHTML = renderToString(<CookieBanner initialHasGa4 />);
  return container;
}

async function hydrate(container: HTMLElement) {
  const onRecoverableError = vi.fn();
  await act(async () => { hydrateRoot(container, <CookieBanner initialHasGa4 />, { onRecoverableError }); });
  return onRecoverableError;
}

const dialog = (container: HTMLElement) => container.querySelector('[role="dialog"]');
const disabled = (container: HTMLElement) => [...container.querySelectorAll('button')].map((b) => b.disabled);

// The settings never arrive: the first paint and hydration must not depend on them.
beforeEach(() => {
  window.localStorage.clear();
  mockFetch(() => new Promise(() => {}));
});

describe('CookieBanner in the first HTML', () => {
  it('is rendered unread, after its script, with inactive buttons and the server flags', () => {
    const container = serverRender();
    expect(container.firstElementChild?.tagName).toBe('SCRIPT');
    expect(dialog(container)?.hasAttribute('data-unread')).toBe(true);
    expect(dialog(container)?.textContent).toContain('Google Analytics');
    expect(disabled(container)).toEqual([true, true]);
  });

  it('offers the analytics choice when either analytics is on, and names what is on', () => {
    const text = (props: React.ComponentProps<typeof CookieBanner>) => renderToString(<CookieBanner {...props} />);
    expect(text({ initialHasPostHog: true })).toContain('Аналітику PostHog ми вмикаємо лише з вашої згоди');
    expect(text({ initialHasPostHog: true })).not.toContain('не використовуємо');
    expect(text({ initialHasGa4: true, initialHasPostHog: true })).toContain('Аналітику Google Analytics і PostHog ми');
    expect(text({})).toContain('не використовуємо');
    expect(text({})).not.toContain('ми вмикаємо');
  });

  it('hydrates into a working banner when there is no choice', async () => {
    const container = serverRender();
    const errors = await hydrate(container);
    expect(errors).not.toHaveBeenCalled();
    expect(dialog(container)?.hasAttribute('data-unread')).toBe(false);
    expect(disabled(container)).toEqual([false, false]);
  });

  it('is removed by hydration when the choice is made', async () => {
    window.localStorage.setItem('cookie_consent', 'necessary');
    const container = serverRender();
    const errors = await hydrate(container);
    expect(errors).not.toHaveBeenCalled();
    expect(dialog(container)).toBeNull();
  });
});
