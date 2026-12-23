/**
 * Серверний редірект гостя з закритих сторінок (08-S7, задача 6.2).
 *
 * Перевіряється ТІЛЬКИ наявність cookie `has_session` (мітка сесії з 1.4, живе стільки ж,
 * скільки refresh). Права й валідність токена proxy не перевіряє — це робить API (401/403)
 * і useRequireAuth на клієнті. По `access` не перевіряємо: він живе 15 хвилин.
 *
 * Список маршрутів тримати в одному наборі з PRIVATE_PATHS у e2e/private-pages.spec.ts.
 * Решта сторінок проходить через proxy лише для лічильників агентного трафіку (12.6).
 * Модулі /b2b і /dealers/apply заморожені (404 за флагами 2.8) — у matcher не входять: гостю там потрібен 404, а не 307.
 * /_next/*, /api/*, статика (шляхи з крапкою) в matcher не входять.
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
  // Та сама умова, що й на клієнті (lib/session-hint.ts): підказка лише при значенні '1'.
  if (request.cookies.get('has_session')?.value === '1') return NextResponse.next();

  const { pathname, search } = request.nextUrl;
  // Абсолютний URL від request.nextUrl (хост із заголовка Host, nginx передає $host): Next сам
  // робить Location відносним для того ж хоста. Відносний рядок у Location ламає proxy (Invalid URL).
  // next збирається з pathname запиту, тож зовнішня адреса туди потрапити не може.
  const url = request.nextUrl.clone();
  url.pathname = '/login';
  url.search = `?next=${encodeURIComponent(pathname + search)}`;
  return NextResponse.redirect(url, 307);
}

export const config = {
  matcher: ['/((?!_next/|api/|.*\\.).*)'],
};
