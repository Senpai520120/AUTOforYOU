'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { ApiError } from '@/api/client';
import { meApi } from '@/api/me';
import { useRequireAuth } from '@/lib/use-require-auth';
import type { User } from '@/lib/types';
import {
  AccountTypeFields, AccountTypeNextSteps, accountProfileErrors, accountProfilePayload, DEFAULT_ACCOUNT_PROFILE,
} from '@/components/forms/AccountTypeFields';
import PhoneInput from '@/components/forms/PhoneInput';
import { phoneError } from '@/lib/phone';
import DirectAudienceSetting from '@/components/messaging/DirectAudienceSetting';
import Link from 'next/link';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import AvatarSettings from '@/components/profile/AvatarSettings';
import { setFlash } from '@/lib/deletion';
import { ACCOUNT_MENU_LABELS } from '@/lib/labels';
import { isSectionVisible, type SiteSections } from '@/lib/sections';

const FIELD_KEYS = ['first_name', 'last_name', 'phone', 'account_types', 'import_regions'] as const;
type FieldErrors = Partial<Record<(typeof FIELD_KEYS)[number], string>>;

function fieldErrors(err: unknown): FieldErrors | null {
  if (!(err instanceof ApiError) || err.status !== 400) return null;
  const data = err.data as Record<string, unknown> | null;
  if (!data || typeof data !== 'object') return null;
  const out: FieldErrors = {};
  for (const key of FIELD_KEYS) {
    const value = data[key];
    if (Array.isArray(value) && value.length) out[key] = String(value[0]);
  }
  return Object.keys(out).length ? out : null;
}

export default function ProfileScreen({ sections }: { sections: SiteSections }) {
  const { user, loading, refreshUser } = useRequireAuth();
  if (loading || !user) return null;
  return <ProfileForm user={user} sections={sections} onSaved={refreshUser} />;
}

function ProfileForm({ user, sections, onSaved }: { user: User; sections: SiteSections; onSaved: () => Promise<void> }) {
  const router = useRouter();
  const [firstName, setFirstName] = useState(user.first_name);
  const [lastName, setLastName] = useState(user.last_name);
  const [phone, setPhone] = useState(user.phone);
  const [account, setAccount] = useState({
    account_types: user.account_types ?? DEFAULT_ACCOUNT_PROFILE.account_types,
    import_regions: user.import_regions ?? DEFAULT_ACCOUNT_PROFILE.import_regions,
  });
  const [errors, setErrors] = useState<FieldErrors>({});
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrors({}); setError('');
    const wrongPhone = phoneError(phone);
    if (wrongPhone) {
      setErrors({ phone: wrongPhone });
      return;
    }
    const accountErrors = accountProfileErrors(account);
    if (Object.keys(accountErrors).length) {
      setErrors(accountErrors);
      return;
    }
    setSaving(true);
    try {
      await meApi.profile.update({
        first_name: firstName.trim(), last_name: lastName.trim(), phone, ...accountProfilePayload(account),
      });
      await onSaved();
      setFlash('Зміни збережено');
      router.push('/me');
    } catch (err) {
      const fields = fieldErrors(err);
      if (fields) setErrors(fields);
      else if (err instanceof ApiError && err.status === 429) setError('Забагато запитів. Спробуйте пізніше.');
      else setError('Не вдалося зберегти. Спробуйте пізніше.');
    } finally {
      setSaving(false);
    }
  };

  const input = 'w-full border border-input rounded-lg px-3 py-2';
  const fieldError = (key: keyof FieldErrors) => errors[key] && (
    <p id={`${key}-error`} role="alert" className="text-destructive text-sm mt-1">{errors[key]}</p>
  );
  return (
    <div className="max-w-2xl mx-auto">
      <CabinetBackLink />
      <h1 className="text-2xl font-medium text-foreground mt-2 mb-6">Профіль</h1>

      <AvatarSettings user={user} onChanged={onSaved} />

      <section className="bg-card border border-border rounded-2xl p-6">
        <p className="text-sm text-muted-foreground mb-4">
          Email: <span className="font-medium text-foreground">{user.email ?? 'не додано'}</span>{' '}
          <Link href="/me/security" className="text-link underline underline-offset-4">{user.email ? 'Змінити' : 'Додати'}</Link>
        </p>
        <form method="post" onSubmit={submit} noValidate className="space-y-4">
          <div>
            <label htmlFor="first-name" className="block text-sm font-medium text-foreground mb-1">Ім&apos;я</label>
            <input id="first-name" maxLength={150} autoComplete="given-name" className={input}
              aria-invalid={!!errors.first_name} aria-describedby={errors.first_name ? 'first_name-error' : undefined}
              value={firstName} onChange={(e) => setFirstName(e.target.value)} />
            {fieldError('first_name')}
          </div>
          <div>
            <label htmlFor="last-name" className="block text-sm font-medium text-foreground mb-1">Прізвище</label>
            <input id="last-name" maxLength={150} autoComplete="family-name" className={input}
              aria-invalid={!!errors.last_name} aria-describedby={errors.last_name ? 'last_name-error' : undefined}
              value={lastName} onChange={(e) => setLastName(e.target.value)} />
            {fieldError('last_name')}
          </div>
          <div>
            <label htmlFor="phone" className="block text-sm font-medium text-foreground mb-1">Телефон</label>
            <PhoneInput id="phone" value={phone} error={errors.phone}
              onValueChange={(value) => { setPhone(value); setErrors((prev) => ({ ...prev, phone: undefined })); }} />
          </div>
          <AccountTypeFields inProfile value={account} errors={errors}
            onChange={setAccount} />
          {error && <p role="alert" data-testid="form-error" className="text-destructive text-sm">{error}</p>}
          <button type="submit" disabled={saving}
            className="bg-primary hover:bg-primary/90 text-primary-foreground font-medium px-5 py-2.5 rounded-xl disabled:opacity-60 transition-colors">
            {saving ? 'Зберігаємо...' : 'Зберегти'}
          </button>
        </form>
        <AccountTypeNextSteps types={user.account_types ?? []} isVerifiedDealer={user.is_verified_dealer} />
      </section>
      <DirectAudienceSetting />
      <nav aria-label="Далі" className="mt-6 flex flex-wrap gap-x-6">
        <Link href="/me" className="inline-flex min-h-11 items-center text-sm text-link underline underline-offset-4">
          До кабінету
        </Link>
        {isSectionVisible('/me/local-listings', { ...sections, user }) && (
          <Link href="/me/local-listings" className="inline-flex min-h-11 items-center text-sm text-link underline underline-offset-4">
            {ACCOUNT_MENU_LABELS.listings}
          </Link>
        )}
      </nav>
    </div>
  );
}
