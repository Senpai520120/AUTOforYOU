'use client';
import { useState } from 'react';
import Link from 'next/link';
import { useAuth } from '@/lib/auth-context';
import { resendErrorText, resendVerificationEmail } from '@/lib/email-verify';
import { TriangleAlert } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

/** The message «Підтвердіть email» with a link to resend the letter; without an email — to add one (9.94). */
export default function EmailNotVerified({ className = '' }: { className?: string }) {
  const [state, setState] = useState<'idle' | 'sending' | 'sent' | 'error'>('idle');
  const [msg, setMsg] = useState('');
  const { user } = useAuth();
  const noEmail = user?.email === null;

  const resend = async () => {
    setState('sending');
    try {
      await resendVerificationEmail();
      setState('sent');
    } catch (err) {
      setMsg(resendErrorText(err));
      setState('error');
    }
  };

  return (
    <div role="alert" className={`flex items-start gap-2 text-sm text-foreground bg-warning/15 border border-warning rounded-lg px-4 py-3 ${className}`}>
      <TriangleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
      {noEmail ? (
        <div>
          <p>Додайте email, щоб виконати цю дію.</p>
          <Link href="/me/security" className="mt-1 inline-flex min-h-11 items-center underline font-medium">Додати email</Link>
        </div>
      ) : (
        <div>
          <p>Підтвердіть email, щоб виконати цю дію. Ми надіслали лист із посиланням на вашу пошту.</p>
          {state === 'sent' ? (
            <p className="mt-1 font-medium">Лист надіслано. Перевірте пошту.</p>
          ) : (
            <button type="button" onClick={resend} disabled={state === 'sending'}
              className="mt-1 inline-flex min-h-11 items-center underline font-medium disabled:opacity-60">
              Надіслати лист ще раз
            </button>
          )}
          {state === 'error' && <p className="mt-1 text-destructive">{msg}</p>}
        </div>
      )}
    </div>
  );
}
