/**
 * Web analytics adapters (task 3.5).
 *
 * A provider is added by one implementation of this interface and an entry in `PROVIDERS` (index.ts);
 * the Meta/TikTok pixels are planned for the «Рост» (Growth) stage (9.29) and are connected the same way.
 */

/** Public IDs from /api/v1/site-settings/ (the analytics field). An empty object = no analytics. */
export interface PublicAnalytics {
  ga4_id?: string;
  cloudflare_token?: string;
  posthog_key?: string;
}

/** Event parameters: categories only. No names, phones, emails, request ids or texts. */
export type EventParams = { source?: 'calculator' | 'listing' | 'landing' | 'register' | 'home' | 'local_listing' | 'ad_landing' };

export interface AnalyticsProvider {
  readonly key: string;
  /** true — switched on only after «Прийняти всі»; false — works without cookies and without consent. */
  readonly requiresConsent: boolean;
  /** The key in PublicAnalytics from which the ID is taken. */
  readonly settingKey: keyof PublicAnalytics;
  /** ID format check: an invalid ID = the provider is disabled, nothing is inserted. */
  isValidId(id: string): boolean;
  load(id: string): void;
  /** Remove the script, turn off sending, delete the provider's cookies. */
  unload(): void;
  /** Delete what an earlier visit has stored. Called whenever there is no consent, loaded or not. Optional. */
  purge?(): void;
  /** Send an event. Called only when the provider is loaded. */
  track(event: string, params: EventParams): void;
  /** A page view on a route change (SPA). Optional. */
  pageView?(): void;
}
