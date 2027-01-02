'use client';

import React, {
  createContext, useCallback, useContext, useEffect, useMemo, useState, useSyncExternalStore,
} from 'react';
import { User } from './types';
import { useRouter } from 'next/navigation';
import { ApiError, AUTH_EXPIRED_EVENT, AUTH_REFRESHED_EVENT, apiGet, apiPost } from '@/api/client';
import { hasSessionHint, hasSsoHint } from './session-hint';
import { clearListingDrafts } from './consent';
import { purgeOldListingDrafts } from './listing-draft';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

/** Sign-in error; captchaRequired — the server requires a captcha (after N failures or CAPTCHA_ON_LOGIN). */
export class LoginError extends Error {
  captchaRequired: boolean;
  constructor(message: string, captchaRequired = false) {
    super(message);
    this.captchaRequired = captchaRequired;
  }
}

export interface LoginCaptcha {
  captcha_token?: string;
  website?: string;
}

interface AuthCtx {
  user: User | null;
  login: (email: string, password: string, captcha?: LoginCaptcha) => Promise<void>;
  logout: () => Promise<void>;
  /** Ends all sessions (all devices) and leads to /login; throws an error if the server did not respond. */
  logoutAll: () => Promise<void>;
  refreshUser: () => Promise<void>;
  /** Nobody known yet. Stays true while the server cannot say who this is: unknown is not a guest. */
  loading: boolean;
  /** The sign-in check failed (429, 5xx, network) and the session may be alive: SessionCheckNotice offers a retry. */
  checkFailed: boolean;
  /** How long the server asked to wait before the next check (429); 0 — it did not. */
  retryAfterMs: number;
}

const AuthContext = createContext<AuthActions | null>(null);

const PROFILE_PATH = '/api/v1/auth/profile/';

/**
 * Until task 1.4 the tokens lay in localStorage; the refresh lives for 7 days and is still accepted
 * from the request body. We remove them from JS reach for those who signed in before the update.
 */
function purgeLegacyTokens() {
  try {
    window.localStorage.removeItem('access');
    window.localStorage.removeItem('refresh');
  } catch {
    // localStorage unavailable (private mode) — nothing to remove.
  }
}

/**
 * The session is an httpOnly cookie (task 1.4): the sign-in state is learned only from the response
 * of GET /auth/profile/. 200 → user, 401 (after a refresh attempt in api/client) → guest.
 */
type AuthState = Pick<AuthCtx, 'user' | 'loading' | 'checkFailed' | 'retryAfterMs'>;

/** What the server renders and what hydration starts from: nobody known yet. */
const SERVER_STATE: AuthState = { user: null, loading: true, checkFailed: false, retryAfterMs: 0 };
const GUEST: AuthState = { user: null, loading: false, checkFailed: false, retryAfterMs: 0 };
const getServerState = () => SERVER_STATE;

/**
 * Sign-in state lives in a small store, not in the context value.
 *
 * Why: React streams a large Suspense boundary (the /register form, a route with loading.tsx) after
 * the shell and reveals it a little later. If a context ABOVE such a boundary changes before the
 * boundary hydrates, React drops the server HTML and renders the boundary on the client; the queued
 * server copy is then revealed too, and the page holds the content twice (one copy hidden).
 * The auth check finishes right after mount, so a changing context value hit exactly that window.
 * With a store the context value never changes: only mounted subscribers re-render, and a boundary
 * that is still dehydrated hydrates normally from SERVER_STATE.
 */
function createAuthStore() {
  let state = SERVER_STATE;
  const listeners = new Set<() => void>();
  return {
    get: () => state,
    set(patch: Partial<AuthState>) {
      state = { ...state, ...patch };
      listeners.forEach((l) => l());
    },
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
  };
}
type AuthStore = ReturnType<typeof createAuthStore>;

interface AuthActions extends Omit<AuthCtx, keyof AuthState> {
  store: AuthStore;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [store] = useState(createAuthStore);

  const fetchProfile = useCallback(async () => {
    try {
      const user = await apiGet<User>(PROFILE_PATH);
      // Another account may have left a draft here, e.g. its session expired without a logout.
      clearListingDrafts(user.id);
      store.set({ user, loading: false, checkFailed: false, retryAfterMs: 0 });
    } catch (err) {
      const asked = err instanceof ApiError && err.status === 429
        ? Number((err.data as { retry_after?: unknown } | null)?.retry_after) : 0;
      // The server drops the hint together with the session. A 401 alone proves nothing: the access token
      // may have expired while the refresh request itself failed.
      if (!hasSessionHint()) store.set(GUEST);
      else if (!store.get().user) store.set({ loading: true, checkFailed: true, retryAfterMs: asked > 0 ? asked * 1000 : 0 });
    }
  }, [store]);

  useEffect(() => {
    purgeLegacyTokens();
    purgeOldListingDrafts();
    // Without a session marker — a guest: profile would give only 401 (and a request under the anonymous limit).
    if (hasSessionHint()) void fetchProfile();
    else store.set(GUEST);
  }, [fetchProfile, store]);

  const router = useRouter();
  useEffect(() => {
    const onExpired = () => store.set(GUEST);
    // SSR does not see the refresh cookie: after a session refresh on the client, re-render
    // the server components with the new access (lib/server-api.ts, serverGetAuthed).
    const onRefreshed = () => router.refresh();
    window.addEventListener(AUTH_EXPIRED_EVENT, onExpired);
    window.addEventListener(AUTH_REFRESHED_EVENT, onRefreshed);
    return () => {
      window.removeEventListener(AUTH_EXPIRED_EVENT, onExpired);
      window.removeEventListener(AUTH_REFRESHED_EVENT, onRefreshed);
    };
  }, [router, store]);

  const login = useCallback(async (email: string, password: string, captcha?: LoginCaptcha) => {
    try {
      await apiPost('/api/v1/auth/token/', { email, password, ...captcha });
    } catch (err) {
      const body = err instanceof ApiError
        ? (err.data as { code?: string; detail?: string; captcha_required?: boolean } | null)
        : null;
      if (err instanceof ApiError && err.status === 400 && body?.code === 'captcha_failed') {
        throw new LoginError('Перевірку не пройдено. Спробуйте ще раз.', true);
      }
      if (err instanceof ApiError && err.status === 401 && body?.code === 'account_blocked') {
        // 1.13: only with the correct password; the text with the time and the reason (9.5) is composed by the
        // server.
        throw new LoginError(body.detail || 'Акаунт заблоковано. Зверніться до підтримки', !!body.captcha_required);
      }
      if (err instanceof ApiError && err.status === 401 && body?.captcha_required) {
        throw new LoginError('Невірний email або пароль', true);
      }
      if (err instanceof ApiError && err.status === 429) {
        const sec = Number((err.data as { retry_after?: unknown } | null)?.retry_after);
        const min = Number.isFinite(sec) && sec > 0 ? Math.ceil(sec / 60) : null;
        throw new Error(
          min ? `Забагато спроб. Спробуйте через ${min} хв.` : TOO_MANY_ATTEMPTS,
        );
      }
      if (err instanceof ApiError && (err.status === 400 || err.status === 401)) {
        throw new Error('Невірний email або пароль');
      }
      throw new Error('Сервіс тимчасово недоступний');
    }
    await fetchProfile();
  }, [fetchProfile]);

  const logout = useCallback(async () => {
    // We read before the request: the server removes the marker together with the session cookie.
    const viaSso = hasSsoHint();
    try {
      // The server revokes the refresh and deletes both cookies (08-S2).
      await apiPost('/api/v1/auth/token/logout/');
    } catch (err) {
      // 400 — «сесію вже завершено», the cookie was also deleted by the server. The rest (network, 403 CSRF,
      // 5xx): the cookies remain — we do not pretend it is a sign-out, otherwise on a shared computer the
      // session stays alive.
      if (!(err instanceof ApiError && err.status === 400)) {
        window.alert('Не вдалося вийти. Перевірте з’єднання і спробуйте ще раз.');
        return;
      }
    }
    clearListingDrafts();
    // A full reload to the home page: the personal data disappears from the tab's memory, and the protected page
    // does not manage to redirect to /login?next=… (08-S2). Sign-in via SSO: also end the Keycloak session
    // (it returns to the home page).
    let target = '/';
    if (viaSso) {
      try {
        target = (await apiPost<{ redirect_url: string }>('/api/v1/auth/oidc/logout/')).redirect_url;
      } catch {
        window.alert('Ви вийшли з сайту, але сесію SSO не завершено. Закрийте браузер на спільному комп’ютері.');
      }
    }
    window.location.assign(target);
  }, []);

  const logoutAll = useCallback(async () => {
    await apiPost('/api/v1/auth/token/logout-all/'); // the error goes to the caller: the cookies remain
    clearListingDrafts();
    store.set(GUEST);
    window.location.assign('/login');
  }, [store]);

  // Stable for the provider's lifetime: changing it would reach dehydrated boundaries (see createAuthStore).
  const actions = useMemo<AuthActions>(
    () => ({ store, login, logout, logoutAll, refreshUser: fetchProfile }),
    [store, login, logout, logoutAll, fetchProfile],
  );

  return <AuthContext.Provider value={actions}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthCtx {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be inside AuthProvider');
  const state = useSyncExternalStore(ctx.store.subscribe, ctx.store.get, getServerState);
  return useMemo(() => {
    const { login, logout, logoutAll, refreshUser } = ctx;
    return { login, logout, logoutAll, refreshUser, ...state };
  }, [ctx, state]);
}
