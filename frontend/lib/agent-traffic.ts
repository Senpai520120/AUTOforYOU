/**
 * Agent traffic segments (task 12.6): AI bots by User-Agent and visitors coming from ChatGPT/Perplexity.
 * Returns a counter key only; the User-Agent and referrer are never sent or stored anywhere.
 * Pure module: covered by e2e/seo.spec.ts without a browser.
 */
import { SEARCH_AGENTS, TRAINING_AGENTS } from './robots-rules';

export type AgentSegment = 'ai_bot_visit' | 'ai_referral';

const BOT_TOKENS = [...SEARCH_AGENTS, ...TRAINING_AGENTS].map((name) => name.toLowerCase());
const AI_HOSTS = ['chatgpt.com', 'chat.openai.com', 'perplexity.ai'];

function isAiHost(host: string): boolean {
  return AI_HOSTS.some((known) => host === known || host.endsWith(`.${known}`));
}

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.toLowerCase();
  } catch {
    return '';
  }
}

export function agentSegment(userAgent: string, referrer: string, utmSource: string): AgentSegment | null {
  const agent = userAgent.toLowerCase();
  if (BOT_TOKENS.some((token) => agent.includes(token))) return 'ai_bot_visit';
  // ChatGPT often sends no Referer but tags its links with utm_source.
  if (isAiHost(hostOf(referrer)) || isAiHost(utmSource.toLowerCase())) return 'ai_referral';
  return null;
}

/**
 * True for a request of an HTML page. Social images and app icons have no extension, so the proxy matcher
 * lets them in;
 * a browser marks fetches of the router (prefetch, refresh) with a Sec-Fetch-Dest other than `document`,
 * while bots send no such header.
 */
export function isPageView(method: string, pathname: string, fetchDest: string | null): boolean {
  if (method !== 'GET' || (fetchDest !== null && fetchDest !== 'document')) return false;
  return !/\/((opengraph|twitter)-image(-\w+)?|icon\d?|apple-icon)$/.test(pathname);
}
