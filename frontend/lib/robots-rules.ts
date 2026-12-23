/**
 * AI bot policy of robots.txt (task 12.3). The policy is the owner's decision: AI_SEARCH_BOTS and
 * AI_TRAINING_BOTS in .env take `allow` or `disallow`; anything else adds no rule, so the bots follow `*`.
 * Pure module: covered by e2e/seo.spec.ts without a browser.
 */
export const SEARCH_AGENTS = ['OAI-SearchBot', 'ChatGPT-User', 'Claude-User', 'PerplexityBot'];
export const TRAINING_AGENTS = ['GPTBot', 'ClaudeBot', 'CCBot', 'Google-Extended'];

export interface RobotsRule { userAgent: string | string[]; allow?: string[]; disallow: string | string[] }

export function buildRobotsRules(
  common: { allow: string[]; disallow: string[] },
  policy: { search?: string; training?: string },
): RobotsRule[] {
  const rules: RobotsRule[] = [{ userAgent: '*', ...common }];
  for (const [agents, value] of [[SEARCH_AGENTS, policy.search], [TRAINING_AGENTS, policy.training]] as const) {
    // A bot with its own group ignores `*`, so an allowed one gets the private paths repeated.
    if (value === 'allow') rules.push({ userAgent: [...agents], ...common });
    if (value === 'disallow') rules.push({ userAgent: [...agents], disallow: '/' });
  }
  return rules;
}
