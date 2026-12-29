import { Send } from 'lucide-react';
import type { SignInLinks } from '@/lib/sign-in-hint.server';
import { ICON_STROKE } from '@/lib/utils';

/** Google's own "G" in its four colours, as its sign-in branding rules require. */
function GoogleMark() {
  return (
    <svg aria-hidden="true" viewBox="0 0 48 48" className="h-5 w-5 shrink-0">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  );
}

const BUTTON = 'flex min-h-11 w-full items-center justify-center gap-3 rounded-xl border border-input bg-card px-4 '
  + 'font-medium text-foreground transition-colors hover:bg-muted motion-safe:active:scale-[0.98]';

/** True when at least one provider is switched on: the caller then separates the buttons from its form. */
export const hasSocialSignIn = (config: SignInLinks | null) =>
  Boolean(config?.google_login_url || config?.telegram_login_url);

/** Plain links, not fetch: the browser goes to the provider and back (9.68). */
export function SocialSignInButtons({ config, next }: { config: SignInLinks | null; next: string }) {
  const query = new URLSearchParams({ next });
  if (!hasSocialSignIn(config)) return null;
  return (
    <div className="space-y-3">
      {config?.google_login_url && (
        <a href={`${config.google_login_url}?${query}`} className={BUTTON}>
          <GoogleMark />
          Увійти через Google
        </a>
      )}
      {config?.telegram_login_url && (
        <a href={`${config.telegram_login_url}?${query}`} className={BUTTON}>
          <Send aria-hidden="true" className="h-5 w-5 shrink-0" strokeWidth={ICON_STROKE} />
          Увійти через Telegram
        </a>
      )}
    </div>
  );
}
