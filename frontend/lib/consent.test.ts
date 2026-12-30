import { describe, expect, it, vi } from 'vitest';
import { COOKIE_ASK_SCRIPT, parseConsent } from './consent';

/** Runs the inline script the way the browser does and says whether it marked <html> to show the banner. */
function scriptAsks(): boolean {
  document.documentElement.removeAttribute('data-cookie-ask');
  new Function(COOKIE_ASK_SCRIPT)();
  return document.documentElement.hasAttribute('data-cookie-ask');
}

describe('COOKIE_ASK_SCRIPT', () => {
  it.each([
    [null, true],
    ['all', false],
    ['necessary', false],
    ['{"level":"all","version":"v1","ts":null}', false],
    ['{"level":"necessary"}', false],
    ['{"level":"all"', true],
    ['{"level":"other"}', true],
    ['{}', true],
    ['"all"', true],
    ['null', true],
    ['', true],
  ])('stored %j: asks = %s, as parseConsent does', (raw, asks) => {
    window.localStorage.clear();
    if (raw !== null) window.localStorage.setItem('cookie_consent', raw);
    expect(scriptAsks()).toBe(asks);
    expect(parseConsent(raw) === null).toBe(asks);
  });

  it('asks when the storage is blocked', () => {
    vi.spyOn(window, 'localStorage', 'get').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError');
    });
    expect(scriptAsks()).toBe(true);
  });
});
