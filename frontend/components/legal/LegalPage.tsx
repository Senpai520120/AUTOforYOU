import type { ReactNode } from 'react';
import type { SiteSettings } from '@/lib/types';
import { NOT_FILLED, OWNER_NOT_CONFIGURED, ownerTitle } from '@/lib/site-settings';
import { formatIsoDay } from '@/lib/format';

interface Props {
  title: string;
  settings: SiteSettings | null;
  /** Показати блок «Власник персональних даних» над текстом. */
  showOwner?: boolean;
  children: ReactNode;
}

/** Реквізити власника: або дані з налаштувань, або чесна заглушка. */
export function OwnerDetails({ settings }: { settings: SiteSettings | null }) {
  if (!settings?.owner_configured) {
    return <span data-testid="owner-missing">{OWNER_NOT_CONFIGURED}</span>;
  }
  return (
    <span data-testid="owner-details">
      <strong>{ownerTitle(settings)}</strong>, код {settings.owner_code}, {settings.owner_address}
    </span>
  );
}

/** Email-посилання або «не заповнено». */
export function EmailOrMissing({ email }: { email: string }) {
  if (!email) return <span className="text-muted-foreground">{NOT_FILLED}</span>;
  return (
    <a href={`mailto:${email}`} className="font-mono text-link hover:underline">
      {email}
    </a>
  );
}

export default function LegalPage({ title, settings, showOwner = true, children }: Props) {
  const approved = settings?.legal_docs_approved === true;
  const date = formatIsoDay(settings?.legal_docs_updated_at);
  return (
    <div className="max-w-3xl mx-auto px-4 py-12">
      {!approved && (
        <p
          data-testid="legal-template-badge"
          className="text-xs bg-warning/15 border border-warning text-foreground rounded-lg px-4 py-2 mb-8"
        >
          Шаблон — потребує перевірки юристом перед публікацією
        </p>
      )}
      <h1 className="text-3xl font-medium text-foreground mb-8">{title}</h1>

      {showOwner && (
        <div className="mb-8 rounded-lg border border-border bg-muted px-4 py-3 text-sm text-foreground">
          <p className="font-medium text-foreground mb-1">Власник персональних даних</p>
          <OwnerDetails settings={settings} />
        </div>
      )}

      <div className="prose max-w-none space-y-6 text-foreground [&_a]:underline">
        {children}
        <p className="text-xs text-muted-foreground mt-10 border-t pt-4">
          Останнє оновлення: {date || NOT_FILLED}
        </p>
      </div>
    </div>
  );
}
