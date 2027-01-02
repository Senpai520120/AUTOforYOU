'use client';
import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import Link from 'next/link';
import { Button } from '@/components/shadcn/button';
import { fetchSiteSettings } from '@/lib/site-settings-client';
import {
  COOKIE_ASK_SCRIPT,
  getRawConsent,
  parseConsent,
  registerLegalVersion,
  setConsent,
  shouldAskAgain,
  subscribeConsent,
  subscribeConsentOpen,
} from '@/lib/consent';

// 'unknown' — on the server and during hydration the choice is not read yet.
// The banner is still in that HTML (it is the largest text of a short page, so it must not wait for the
// scripts), hidden by CSS unless COOKIE_ASK_SCRIPT finds no choice. The snapshot is a raw string
// (a primitive); parsing is below.
type Snapshot = string | null | 'unknown';

const getServerSnapshot = (): Snapshot => 'unknown';

const LEVEL_LABELS = { necessary: 'Лише необхідні', all: 'Прийняті всі' } as const;

// The analytics flags come from the server so that the text of the first paint does not change later.
export default function CookieBanner({ initialHasGa4 = false, initialHasPostHog = false, initialHasCf = false }: {
  initialHasGa4?: boolean;
  initialHasPostHog?: boolean;
  initialHasCf?: boolean;
}) {
  const raw = useSyncExternalStore<Snapshot>(subscribeConsent, getRawConsent, getServerSnapshot);
  const [legal, setLegal] = useState<{ version: string; reconsent: boolean }>({ version: '', reconsent: false });
  const [forceOpen, setForceOpen] = useState(false);
  const [hasGa4, setHasGa4] = useState(initialHasGa4);
  const [hasPostHog, setHasPostHog] = useState(initialHasPostHog);
  const [hasCf, setHasCf] = useState(initialHasCf);

  // Public settings: the document version and the re-consent flag. If the API is unavailable
  // or fails → no version, and the banner behaves as before.
  useEffect(() => {
    let alive = true;
    fetchSiteSettings()
      .then((s) => {
        if (!alive) return;
        const version = typeof s?.legal_docs_version === 'string' ? s.legal_docs_version : '';
        const reconsent = s?.legal_docs_reconsent_required === true;
        registerLegalVersion(version, reconsent);
        setLegal({ version, reconsent });
        setHasGa4(!!s?.analytics?.ga4_id);
        setHasPostHog(!!s?.analytics?.posthog_key);
        setHasCf(!!s?.analytics?.cloudflare_token);
      })
      .catch(() => { if (alive) registerLegalVersion(''); });
    return () => { alive = false; };
  }, []);

  useEffect(() => subscribeConsentOpen(() => setForceOpen(true)), []);

  const unread = raw === 'unknown';
  const stored = unread ? null : parseConsent(raw);
  const ask = stored === null || shouldAskAgain(stored.version, legal.version, legal.reconsent);
  const visible = !unread && (ask || forceOpen);

  // 6.6: the banner height goes into --cookie-banner-h, so the bottom mobile panel stands above it; 0 — when
  // there is no banner.
  const rootRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const docEl = document.documentElement;
    const el = rootRef.current;
    if (!visible || !el) {
      docEl.style.setProperty('--cookie-banner-h', '0px');
      return;
    }
    const publish = () => docEl.style.setProperty('--cookie-banner-h', `${el.offsetHeight}px`);
    publish();
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(publish) : null;
    observer?.observe(el);
    return () => {
      observer?.disconnect();
      docEl.style.setProperty('--cookie-banner-h', '0px');
    };
  }, [visible]);

  if (!unread && !visible) return null;

  // The analytics that waits for the consent, named in the text.
  const consentAnalytics = [hasGa4 && 'Google Analytics', hasPostHog && 'PostHog'].filter(Boolean).join(' і ');

  const choose = (level: 'necessary' | 'all') => {
    setConsent(level, legal.version || null);
    setForceOpen(false);
  };

  return (
    <>
      {/* Only in the server HTML and during hydration: React does not run a script it creates itself. */}
      {unread && <script dangerouslySetInnerHTML={{ __html: COOKIE_ASK_SCRIPT }} />}
      <div
        ref={rootRef}
        role="dialog"
        aria-label="Налаштування файлів cookie"
        data-on-dark
        data-unread={unread ? '' : undefined}
        className="fixed bottom-0 inset-x-0 z-[45] bg-footer text-header-foreground px-4 py-4 shadow-lg"
      >
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-start sm:items-center gap-4">
          <p className="text-xs sm:text-sm flex-1">
            Ми використовуємо файли cookie, потрібні для входу в акаунт і захисту від підроблених
            запитів.
            {consentAnalytics && ` Аналітику ${consentAnalytics} ми вмикаємо лише з вашої згоди («Прийняти всі»).`}
            {hasCf && ' Статистику відвідувань Cloudflare Web Analytics збираємо без cookie.'}
            {!consentAnalytics && !hasCf && ' Інших (аналітичних чи рекламних) cookie ми не використовуємо.'}{' '}
            <Link href="/cookies" className="underline underline-offset-2 hover:text-accent transition-colors">
              Що саме зберігається
            </Link>
            {stored && (
              <>
                {' '}
                <span data-testid="cookie-current-choice">
                  Ваш поточний вибір: {LEVEL_LABELS[stored.level]}.
                </span>
              </>
            )}
          </p>
          <div className="flex flex-wrap gap-3 shrink-0">
            <Button
              type="button"
              variant="outline"
              disabled={unread}
              onClick={() => choose('necessary')}
              className="disabled:opacity-100 border-footer-muted bg-transparent text-header-foreground hover:bg-header-foreground/10 hover:text-header-foreground focus-visible:ring-header-foreground"
            >
              Лише необхідні
            </Button>
            <Button
              type="button"
              disabled={unread}
              onClick={() => choose('all')}
              className="disabled:opacity-100 bg-accent font-medium text-accent-foreground hover:bg-accent/90 focus-visible:ring-header-foreground"
            >
              Прийняти всі
            </Button>
            {forceOpen && (
              <Button
                type="button"
                variant="link"
                onClick={() => setForceOpen(false)}
                className="text-footer-foreground underline hover:text-header-foreground focus-visible:ring-header-foreground"
              >
                Закрити
              </Button>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
