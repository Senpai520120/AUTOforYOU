import { TOO_MANY_ATTEMPTS } from '@/lib/errors';

/** Sign-in through Google and Telegram (9.68). The backend answers a refusal with a code only. */

export type SocialProvider = 'google' | 'telegram';

export const PROVIDER_NAMES: Record<SocialProvider, string> = { google: 'Google', telegram: 'Telegram' };

const isProvider = (value: string | null): value is SocialProvider => value === 'google' || value === 'telegram';

const connectHint = (name: string) => `Увійдіть паролем і підключіть ${name} у кабінеті, розділ «Безпека».`;

/** Text for /login?auth_error=<code>&provider=<google|telegram>; '' without an error. */
export function signInErrorText(code: string | null, provider: string | null): string {
  if (!code) return '';
  const name = isProvider(provider) ? PROVIDER_NAMES[provider] : 'зовнішній сервіс';
  if (code === 'no_account') {
    return `Акаунта з цим ${name} ще немає. Спочатку зареєструйтеся, потім підключіть ${name} у кабінеті, розділ «Безпека».`;
  }
  if (code === 'not_allowed') {
    return `Увійти через ${name} у цей акаунт не можна. ${connectHint(name)} Не пам’ятаєте пароль — натисніть «Забули пароль?».`;
  }
  if (code === 'cancelled') return `Вхід через ${name} скасовано.`;
  if (code === 'throttled') return TOO_MANY_ATTEMPTS;
  return `Не вдалося увійти через ${name}. Спробуйте ще раз.`;
}

/** Text for /me/security?auth_error=<code>&provider=<…> after an attempt to connect. */
export function connectErrorText(code: string | null, provider: string | null): string {
  if (!code) return '';
  const name = isProvider(provider) ? PROVIDER_NAMES[provider] : 'зовнішній сервіс';
  if (code === 'taken') return `Цей акаунт ${name} вже використовується. Оберіть інший.`;
  if (code === 'already_connected') return `Уже підключено інший акаунт ${name}. Спочатку відключіть його.`;
  if (code === 'email_not_verified') return 'Спочатку підтвердіть email за посиланням із листа.';
  if (code === 'cancelled') return `Підключення ${name} скасовано.`;
  if (code === 'throttled') return TOO_MANY_ATTEMPTS;
  return `Не вдалося підключити ${name}. Спробуйте ще раз.`;
}
