import type { EventParams } from './types';

/**
 * The single list of the site's events. The value is the event name in GA4 (recommended names where they
 * exist).
 */
export const EVENTS = {
  calculator_calculate: 'calculator_calculate',
  lead_submit: 'generate_lead',
  sign_up: 'sign_up',
  phone_reveal: 'phone_reveal',
  listing_submit: 'listing_submit',
  // 6.6: a click on the bottom mobile panel of the card (only source, no personal data)
  mobile_bar_click: 'mobile_bar_click',
} as const;

export type EventName = keyof typeof EVENTS;

const SOURCES = new Set(['calculator', 'listing', 'landing', 'register', 'home', 'local_listing', 'ad_landing']);

/** Whitelisting of parameters: only `source` from a known list, nothing else. */
export function sanitizeParams(params: unknown): EventParams {
  if (params && typeof params === 'object') {
    const source = (params as { source?: unknown }).source;
    if (typeof source === 'string' && SOURCES.has(source)) return { source: source as EventParams['source'] };
  }
  return {};
}
