import { Check, Circle } from 'lucide-react';
import { PASSWORD_MIN_LENGTH } from '@/lib/field-validity';
import { ICON_STROKE } from '@/lib/utils';

/**
 * Password rules visible before typing and ticked off while typing (10.36 item 17).
 * Rules mirror the backend validators; the server stays the source of truth.
 */
export function passwordRules(password: string, password2: string) {
  return [
    { id: 'length', label: `Щонайменше ${PASSWORD_MIN_LENGTH} символів`, ok: password.length >= PASSWORD_MIN_LENGTH },
    { id: 'not-numeric', label: 'Не лише цифри', ok: password.length > 0 && !/^\d+$/.test(password) },
    { id: 'match', label: 'Паролі збігаються', ok: password.length > 0 && password === password2 },
  ];
}

export function PasswordRequirements({ id, password, password2 }: { id: string; password: string; password2: string }) {
  return (
    // No aria-label on the list: as the description of a field it would replace the rules themselves.
    <div id={id}>
      <span className="sr-only">Вимоги до пароля:</span>
      <ul className="space-y-1 text-sm" data-testid="password-rules">
        {passwordRules(password, password2).map((r) => (
          <li key={r.id} data-rule={r.id} data-ok={r.ok}
            className={r.ok ? 'flex items-center gap-2 text-foreground' : 'flex items-center gap-2 text-muted-foreground'}>
            {r.ok
              ? <Check className="size-4 text-success" strokeWidth={ICON_STROKE} aria-hidden />
              : <Circle className="size-4" strokeWidth={ICON_STROKE} aria-hidden />}
            <span>{r.label}</span>
            <span className="sr-only">{r.ok ? '— виконано' : '— ще ні'}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
