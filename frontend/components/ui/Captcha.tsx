'use client';
/**
 * Captcha (task 1.6, Н-33). A single component for all the Q2 points.
 *
 * - provider=turnstile: the Cloudflare script is loaded only here, the widget is drawn;
 * - provider=honeypot: only a hidden `website` field; the form token is given after
 *   a minimum fill time (otherwise the server rejects a "too fast" form);
 * - provider=off: token '' (the form may be submitted);
 * - `onToken(null)` — no token / token expired (the submit button is inactive);
 * - changing `resetKey` resets the widget: after EACH server response the form does resetKey++.
 *
 * A check that did not load is said here, with a button that loads it again: otherwise the form would stay
 * with a disabled submit button and no way out.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { apiGet } from '@/api/client';
import { Button } from '@/components/shadcn/button';
import type { AuthConfig, CaptchaConfig } from '@/lib/captcha';

const SCRIPT_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
// A bit more than CAPTCHA_MIN_FILL_SECONDS=3 on the server.
const HONEYPOT_DELAY_MS = 3200;
// The height of the Turnstile widget: kept so that it does not push the button down when it appears.
const WIDGET_HEIGHT = 'min-h-[65px]';
export const CAPTCHA_LOAD_ERROR =
  'Не вдалося завантажити перевірку. Вимкніть блокувальник або спробуйте пізніше';

interface TurnstileApi {
  render: (el: HTMLElement, opts: Record<string, unknown>) => string;
  reset: (id?: string) => void;
  remove: (id?: string) => void;
}
declare global {
  interface Window { turnstile?: TurnstileApi }
}

let scriptPromise: Promise<TurnstileApi> | null = null;

function loadTurnstile(): Promise<TurnstileApi> {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  if (!scriptPromise) {
    scriptPromise = new Promise<TurnstileApi>((resolve, reject) => {
      const s = document.createElement('script');
      s.src = SCRIPT_SRC;
      s.async = true;
      s.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error('no turnstile')));
      s.onerror = () => reject(new Error('script blocked'));
      document.head.appendChild(s);
    }).catch((e) => {
      scriptPromise = null; // allow a retry
      document.querySelector(`script[src="${SCRIPT_SRC}"]`)?.remove();
      throw e;
    });
  }
  return scriptPromise;
}

interface Props {
  config: CaptchaConfig | null;
  onToken: (token: string | null) => void;
  resetKey?: number;
  onHoneypot?: (value: string) => void;
  /** The settings of the check did not load (`useAuthConfig().error`). A form with its own message leaves it out. */
  configFailed?: boolean;
  onRetryConfig?: () => void;
  /** For a form that says why its button is disabled. */
  onFailedChange?: (failed: boolean) => void;
  /** The provider the server expects: its place is kept while the settings load. */
  expected?: CaptchaConfig['provider'];
}

interface ProviderProps {
  onToken: (token: string | null) => void;
  resetKey: number;
  /** Grows with every «Спробувати ще раз». */
  attempt: number;
  onFail: () => void;
}

export default function Captcha({
  config, onToken, resetKey = 0, onHoneypot, configFailed = false, onRetryConfig, onFailedChange, expected,
}: Props) {
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const report = useCallback((value: boolean) => {
    setFailed(value);
    onFailedChange?.(value);
  }, [onFailedChange]);
  const receive = useCallback((token: string | null) => {
    if (token !== null) report(false);
    onToken(token);
  }, [onToken, report]);
  const onFail = useCallback(() => {
    onToken(null);
    report(true);
  }, [onToken, report]);

  const retry = () => {
    if (configFailed) onRetryConfig?.();
    else {
      report(false);
      setAttempt((n) => n + 1);
    }
  };

  const shared = { onToken: receive, resetKey, attempt, onFail };
  return (
    <>
      {config?.provider === 'turnstile' ? <TurnstileWidget siteKey={config.site_key} {...shared} />
        : config?.provider === 'honeypot' ? <Honeypot initialToken={config.form_token ?? ''} onHoneypot={onHoneypot} {...shared} />
        : <Off active={config?.provider === 'off'} onToken={receive} />}
      {!config && !configFailed && expected === 'turnstile' && <div className={WIDGET_HEIGHT} />}
      {(failed || configFailed) && (
        <div role="alert" data-testid="captcha-failed" className="text-sm text-destructive">
          <p>{CAPTCHA_LOAD_ERROR}</p>
          <Button type="button" variant="outline" onClick={retry} className="mt-2">Спробувати ще раз</Button>
        </div>
      )}
    </>
  );
}

function Off({ active, onToken }: { active: boolean; onToken: (t: string | null) => void }) {
  useEffect(() => { onToken(active ? '' : null); }, [active, onToken]);
  return null;
}

function Honeypot({ initialToken, onToken, onHoneypot, resetKey, attempt, onFail }: ProviderProps & {
  initialToken: string; onHoneypot?: (v: string) => void;
}) {
  // form_token is one-time: after each server response (resetKey++) we take a NEW one from /auth/config/.
  // A widget mounted again after a response (the form reopens after «sent») must not reuse the config's token.
  const [formToken, setFormToken] = useState(resetKey ? null : initialToken);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      if (!resetKey) return;
    }
    let alive = true;
    onToken(null);
    apiGet<AuthConfig>('/api/v1/auth/config/')
      .then((c) => { if (alive) setFormToken(c.captcha.form_token ?? ''); })
      .catch(() => { if (alive) onFail(); });
    return () => { alive = false; };
  }, [resetKey, attempt, onToken, onFail]);
  useEffect(() => {
    onToken(null);
    if (formToken === null) return;
    const t = window.setTimeout(() => onToken(formToken), HONEYPOT_DELAY_MS);
    return () => window.clearTimeout(t);
  }, [formToken, onToken]);
  return (
    <div aria-hidden="true" style={{ position: 'absolute', left: '-10000px', width: 1, height: 1, overflow: 'hidden' }}>
      <input type="text" name="website" tabIndex={-1} autoComplete="off" defaultValue=""
        onChange={(e) => onHoneypot?.(e.target.value)} />
    </div>
  );
}

function TurnstileWidget({ siteKey, onToken, resetKey, attempt, onFail }: ProviderProps & { siteKey: string }) {
  const box = useRef<HTMLDivElement>(null);
  const widgetId = useRef<string | null>(null);
  const firstReset = useRef(true);
  const onTokenRef = useRef(onToken);
  const onFailRef = useRef(onFail);
  useEffect(() => {
    onTokenRef.current = onToken;
    onFailRef.current = onFail;
  }, [onToken, onFail]);

  useEffect(() => {
    let alive = true;
    onTokenRef.current(null);
    loadTurnstile()
      .then((api) => {
        if (!alive || !box.current) return;
        widgetId.current = api.render(box.current, {
          sitekey: siteKey,
          callback: (t: string) => onTokenRef.current(t),
          'expired-callback': () => onTokenRef.current(null),
          'error-callback': () => onFailRef.current(),
        });
      })
      .catch(() => { if (alive) onFailRef.current(); });
    return () => {
      alive = false;
      if (widgetId.current && window.turnstile) window.turnstile.remove(widgetId.current);
      widgetId.current = null;
    };
  }, [siteKey, attempt]);

  useEffect(() => {
    if (firstReset.current) { firstReset.current = false; return; }
    onTokenRef.current(null);
    if (widgetId.current && window.turnstile) window.turnstile.reset(widgetId.current);
  }, [resetKey]);

  return <div ref={box} className={WIDGET_HEIGHT} data-testid="captcha-widget" />;
}
