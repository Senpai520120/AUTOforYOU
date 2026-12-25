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

/** Помилка входу; captchaRequired — сервер вимагає капчу (після N невдач або CAPTCHA_ON_LOGIN). */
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
  /** Завершує всі сесії (усі пристрої) і веде на /login; кидає помилку, якщо сервер не відповів. */
  logoutAll: () => Promise<void>;
  refreshUser: () => Promise<void>;
  /** Nobody known yet. Stays true while the server cannot say who this is: unknown is not a guest. */
  loading: boolean;
  /** The sign-in check failed (429, 5xx, network) and the session may be alive: SessionCheckNotice offers a retry. */
  checkFailed: boolean;
}

const AuthContext = createContext<AuthActions | null>(null);

const PROFILE_PATH = '/api/v1/auth/profile/';

/**
 * До задачі 1.4 токени лежали в localStorage; refresh живе 7 днів і досі приймається
 * з тіла запиту. Прибираємо їх з досяжності JS у тих, хто входив до оновлення.
 */
function purgeLegacyTokens() {
  try {
    window.localStorage.removeItem('access');
    window.localStorage.removeItem('refresh');
  } catch {
    // localStorage недоступний (приватний режим) — прибирати нічого.
  }
}

/**
 * Сесія — httpOnly-cookie (задача 1.4): стан входу дізнаємось лише з відповіді
 * GET /auth/profile/. 200 → user, 401 (після спроби refresh у api/client) → гість.
 */
type AuthState = Pick<AuthCtx, 'user' | 'loading' | 'checkFailed'>;

/** What the server renders and what hydration starts from: nobody known yet. */
const SERVER_STATE: AuthState = { user: null, loading: true, checkFailed: false };
const GUEST: AuthState = { user: null, loading: false, checkFailed: false };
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
      store.set({ user, loading: false, checkFailed: false });
    } catch {
      // The server drops the hint together with the session. A 401 alone proves nothing: the access token
      // may have expired while the refresh request itself failed.
      if (!hasSessionHint()) store.set(GUEST);
      else if (!store.get().user) store.set({ loading: true, checkFailed: true });
    }
  }, [store]);

  useEffect(() => {
    purgeLegacyTokens();
    purgeOldListingDrafts();
    // Без мітки сесії гість: profile дав би лише 401 (і запит під анонімний ліміт).
    if (hasSessionHint()) void fetchProfile();
    else store.set(GUEST);
  }, [fetchProfile, store]);

  const router = useRouter();
  useEffect(() => {
    const onExpired = () => store.set(GUEST);
    // SSR не бачить refresh-cookie: після оновлення сесії на клієнті перерендерити
    // серверні компоненти з новим access (lib/server-api.ts, serverGetAuthed).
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
        // 1.13: лише за правильного пароля; текст із строком і причиною (9.5) складає сервер.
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
    // Читаємо до запиту: сервер видаляє мітку разом з cookie сесії.
    const viaSso = hasSsoHint();
    try {
      // Сервер відкликає refresh і видаляє обидві cookie (08-S2).
      await apiPost('/api/v1/auth/token/logout/');
    } catch (err) {
      // 400 — «сесію вже завершено», cookie сервер теж видалив. Решта (мережа, 403 CSRF,
      // 5xx): cookie лишилися — не вдаємо вихід, інакше на спільному комп'ютері сесія жива.
      if (!(err instanceof ApiError && err.status === 400)) {
        window.alert('Не вдалося вийти. Перевірте з’єднання і спробуйте ще раз.');
        return;
      }
    }
    clearListingDrafts();
    // Повне перезавантаження на головну: з пам'яті вкладки зникають особисті дані,
    // а захищена сторінка не встигає перекинути на /login?next=… (08-S2).
    // Вхід через SSO: ще й завершити сесію Keycloak (він поверне на головну).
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
    await apiPost('/api/v1/auth/token/logout-all/'); // помилка йде до викликача: cookie лишилися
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
