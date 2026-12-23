/**
 * Delivery of one agent traffic counter to the backend (task 12.6), server side only.
 * Never throws. A broken counter is logged once until it works again, so a backend outage
 * does not write a line per page view. The message carries no URL, User-Agent or referrer.
 */
import type { AgentSegment } from './agent-traffic';

let failing = false;

export async function sendAgentVisit(api: string, secret: string, key: AgentSegment): Promise<void> {
  let failure: string | null = null;
  try {
    const response = await fetch(`${api}/api/v1/metrics/agent/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Internal-SSR-Key': secret },
      body: JSON.stringify({ key }),
      // A redirect (e.g. to https) would turn the POST into a GET and could leak the key.
      redirect: 'error',
      signal: AbortSignal.timeout(2000),
    });
    if (!response.ok) failure = `HTTP ${response.status}`;
  } catch (error) {
    failure = error instanceof Error ? error.name : 'unknown error';
  }
  if (failure && !failing) console.warn(`agent traffic counter failed: ${failure}`);
  failing = failure !== null;
}
