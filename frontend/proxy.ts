/**
 * Server-side redirect of a guest from closed pages (08-S7, task 6.2).
 *
 * ONLY the presence of the `has_session` cookie is checked (the session marker from 1.4; it lives as long as
 * the refresh). Rights and token validity are not checked by the proxy — the API does it (401/403)
 * and useRequireAuth on the client. The `access` is not checked: it lives 15 minutes.
 *
 * Keep the route list in one set with PRIVATE_PATHS in e2e/private-pages.spec.ts.
 * The other pages pass through the proxy only for the agent-traffic counters (12.6).
 * The modules /b2b and /dealers/apply are frozen (404 by the 2.8 flags) — they are not in the matcher: a
 * guest needs a 404 there, not a 307.
 * /_next/*, /api/*, static files (paths with a dot) are not in the matcher.
 */
import { NextResponse } from 'next/server';
import type { NextFetchEvent, NextRequest } from 'next/server';
import { sendAgentVisit } from '@/lib/agent-counter';
import { agentSegment, isPageView } from '@/lib/agent-traffic';

const PRIVATE_PATH = /^\/(me(\/.*)?|local\/new|local\/[^/]+\/edit)\/?$/;

/** Fire-and-forget counter: the page never waits for it and never fails because of it. */
function countAgentVisit(request: NextRequest, event: NextFetchEvent) {
  if (!isPageView(request.method, request.nextUrl.pathname, request.headers.get('sec-fetch-dest'))) return;
  const key = agentSegment(
    request.headers.get('user-agent') ?? '',
    request.headers.get('referer') ?? '',
    request.nextUrl.searchParams.get('utm_source') ?? '',
  );
  const api = (process.env.INTERNAL_API_URL ?? '').trim().replace(/\/+$/, '');
  const secret = (process.env.INTERNAL_SSR_KEY ?? '').trim();
  if (!key || !api || !secret) return;
  event.waitUntil(sendAgentVisit(api, secret, key));
}

export function proxy(request: NextRequest, event: NextFetchEvent) {
  countAgentVisit(request, event);
  if (!PRIVATE_PATH.test(request.nextUrl.pathname)) return NextResponse.next();
  // The same condition as on the client (lib/session-hint.ts): the hint only with the value '1'.
  if (request.cookies.get('has_session')?.value === '1') return NextResponse.next();

  const { pathname, search } = request.nextUrl;
  // An absolute URL from request.nextUrl (the host from the Host header, nginx passes $host): Next itself
  // makes Location relative for the same host. A relative string in Location breaks the proxy (Invalid URL).
  // next is built from the request's pathname, so an external address cannot get into it.
  const url = request.nextUrl.clone();
  url.pathname = '/login';
  url.search = `?next=${encodeURIComponent(pathname + search)}`;
  return NextResponse.redirect(url, 307);
}

export const config = {
  matcher: ['/((?!_next/|api/|.*\\.).*)'],
};
