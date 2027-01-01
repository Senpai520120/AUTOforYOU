'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { ApiError, apiGet, apiPost } from '@/api/client';
import { Badge } from '@/components/shadcn/badge';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Label } from '@/components/shadcn/label';
import { apiErrorText } from '@/lib/captcha';
import { connectErrorText, PROVIDER_NAMES, type SocialProvider } from '@/lib/social-login';
import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

const PATH = '/api/v1/auth/me/identities/';

interface Method {
  provider: SocialProvider;
  connected: boolean;
}

interface Methods {
  has_password: boolean;
  methods: Method[];
}

interface Props {
  /** Changes when the list has to be read again: a password change may have removed ways to sign in. */
  version: number;
  /** Without an email there is no password to set, so nothing here can be changed (9.94). */
  hasEmail: boolean;
  onConnectedChange: (hasConnected: boolean) => void;
}

/** 9.68: ways to sign in besides the password. Hidden while both providers are off (404). */
export function SignInMethodsSection({ version, hasEmail, onConnectedChange }: Props) {
  const params = useSearchParams();
  const connected = params.get('connected') as SocialProvider | null;
  const [state, setState] = useState<Methods | null>(null);
  const [password, setPassword] = useState('');
  // With `action` the refusal belongs to another section (9.94: adding an email).
  const [error, setError] = useState(() =>
    params.get('action') ? '' : connectErrorText(params.get('auth_error'), params.get('provider')));
  const [done, setDone] = useState(() =>
    connected && PROVIDER_NAMES[connected] ? `${PROVIDER_NAMES[connected]} підключено.` : '');
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => apiGet<Methods>(PATH).then(setState), []);
  useEffect(() => {
    load().catch(err => {
      if (!(err instanceof ApiError && err.status === 404)) setError('Не вдалося завантажити способи входу.');
    });
  }, [load, version]);
  useEffect(() => {
    onConnectedChange(Boolean(state?.methods.some(method => method.connected)));
  }, [state, onConnectedChange]);

  if (!state) return error ? <p role="alert" className="text-destructive text-sm mb-6">{error}</p> : null;

  const run = async (action: () => Promise<unknown>) => {
    if (!password) {
      setError('Введіть пароль від акаунту.');
      return;
    }
    setBusy(true); setError(''); setDone('');
    try {
      await action();
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) setError(TOO_MANY_ATTEMPTS);
      else setError(apiErrorText(err, 'Не вдалося виконати дію. Спробуйте ще раз.'));
    } finally {
      setBusy(false);
    }
  };

  const connect = (provider: SocialProvider) => run(async () => {
    const { redirect_url } = await apiPost<{ redirect_url: string }>(`${PATH}${provider}/connect/`, { password });
    window.location.assign(redirect_url);
  });

  const disconnect = (provider: SocialProvider) => run(async () => {
    await apiPost(`${PATH}${provider}/disconnect/`, { password });
    await load();
    setPassword('');
    setDone(`${PROVIDER_NAMES[provider]} відключено.`);
  });

  return (
    <section aria-labelledby="sign-in-methods-title" className="bg-card border border-border rounded-2xl p-6 mb-6">
      <h2 id="sign-in-methods-title" className="text-lg font-medium text-foreground mb-2">Способи входу</h2>
      {state.has_password ? (
        <div className="mb-3">
          <Label htmlFor="sign-in-methods-password" className="mb-1">Пароль, щоб змінити способи входу</Label>
          <Input id="sign-in-methods-password" type="password" autoComplete="current-password" value={password}
            onChange={e => setPassword(e.target.value)} />
        </div>
      ) : (
        <p className="text-sm text-muted-foreground mb-3">
          {hasEmail ? (
            <>
              Щоб змінити способи входу, спочатку задайте пароль:{' '}
              <Link href="/password-reset" className="text-link underline">«Забули пароль?»</Link>.
            </>
          ) : 'Щоб змінити способи входу, спочатку додайте email, а потім задайте пароль.'}
        </p>
      )}
      <ul className="divide-y divide-border">
        {state.methods.map(({ provider, connected: isConnected }) => (
          <li key={provider} data-testid={`sign-in-${provider}`}
            className="flex flex-wrap items-center justify-between gap-2 py-3">
            <p className="text-sm font-medium text-foreground">
              {PROVIDER_NAMES[provider]}{' '}
              {isConnected && <Badge variant="secondary">Підключено</Badge>}
            </p>
            {!hasEmail ? null : isConnected ? (
              <Button type="button" variant="outline" className="min-h-11" disabled={busy || !state.has_password}
                onClick={() => disconnect(provider)} aria-label={`Відключити ${PROVIDER_NAMES[provider]}`}>
                Відключити
              </Button>
            ) : (
              <Button type="button" variant="outline" className="min-h-11" disabled={busy || !state.has_password}
                onClick={() => connect(provider)} aria-label={`Підключити ${PROVIDER_NAMES[provider]}`}>
                Підключити
              </Button>
            )}
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="text-destructive text-sm mt-2">{error}</p>}
      {done && <p role="status" className="text-success text-sm mt-2">{done}</p>}
    </section>
  );
}
