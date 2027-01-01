import Link from 'next/link';
import { AGE_18_LABEL } from '@/lib/labels';

const CHECKBOX = 'mt-0.5 h-4 w-4 rounded border-input accent-primary focus:ring-2 focus:ring-ring cursor-pointer';
const TEXT = 'text-sm text-muted-foreground cursor-pointer leading-snug';

/** The two consents every new account needs (registration and sign-up through Google or Telegram). */
export function ConsentFields({ terms, adult, onTerms, onAdult }: {
  terms: boolean;
  adult: boolean;
  onTerms: (value: boolean) => void;
  onAdult: (value: boolean) => void;
}) {
  return (
    <>
      <div className="flex items-start gap-3 pt-1">
        <input id="agreed_to_terms" type="checkbox" checked={terms} onChange={e => onTerms(e.target.checked)}
          className={CHECKBOX} required />
        <label htmlFor="agreed_to_terms" className={TEXT}>
          Погоджуюсь з{' '}
          <Link href="/terms" className="text-link hover:underline" target="_blank" rel="noopener">
            Умовами використання
          </Link>{' '}
          та{' '}
          <Link href="/privacy" className="text-link hover:underline" target="_blank" rel="noopener">
            Політикою конфіденційності
          </Link>
        </label>
      </div>

      <div className="flex items-start gap-3">
        <input id="confirmed_age_18" type="checkbox" checked={adult} onChange={e => onAdult(e.target.checked)}
          className={CHECKBOX} required />
        <label htmlFor="confirmed_age_18" className={TEXT}>{AGE_18_LABEL}</label>
      </div>
    </>
  );
}
