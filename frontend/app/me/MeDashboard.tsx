'use client';
import { useRequireAuth } from '@/lib/use-require-auth';
import Link from 'next/link';
import { useState } from 'react';
import { resendErrorText, resendVerificationEmail } from '@/lib/email-verify';
import LoadingState from '@/components/ui/LoadingState';
import type { SiteSections } from '@/lib/sections';
import { ICON_STROKE } from '@/lib/utils';
import { DECLARED_TYPE_LABELS, VERIFIED_DEALER_LABEL } from '@/lib/labels';
import { accountTypesWithProfile } from '@/lib/cabinet';
import { cabinetMenu, type CabinetGroup } from '@/lib/cabinet-menu';
import Avatar from '@/components/ui/Avatar';
import CountBadge from '@/components/ui/CountBadge';
import { ownDisplayName } from '@/lib/avatar';
import { newRequestsCount } from '@/lib/plural';
import { useUnreadCounts } from '@/lib/unread-counts';
import { accountName, formatDate } from '@/lib/format';

// Only real roles get a badge: a buyer and a self-declared type are not a status.
const ROLE_LABELS: Record<string, string> = {
  broker: 'Брокер',
  moderator: 'Модератор',
  admin: 'Адмін',
};

function VerifyEmailBanner() {
  const [state, setState] = useState<'idle' | 'sending' | 'sent' | 'error'>('idle');
  const [msg, setMsg] = useState('');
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
    <div role="status" data-testid="verify-email-banner"
      className="mb-6 bg-warning/15 border border-warning rounded-2xl p-4 text-sm text-foreground">
      <p className="font-medium">Підтвердіть email</p>
      <p className="mt-1">Без підтвердження не можна додавати оголошення, писати повідомлення та подавати заявку дилера.</p>
      {state === 'sent' ? (
        <p className="mt-2 font-medium">Лист надіслано. Перевірте пошту.</p>
      ) : (
        <button type="button" onClick={resend} disabled={state === 'sending'}
          className="mt-2 bg-accent hover:bg-accent/90 disabled:opacity-60 text-accent-foreground font-medium px-4 py-1.5 rounded-lg">
          Надіслати ще раз
        </button>
      )}
      {state === 'error' && <p className="mt-2 text-destructive">{msg}</p>}
    </div>
  );
}

/** 9.94: nothing to confirm yet — the way to the confirmation is adding an address. */
function AddEmailBanner() {
  return (
    <div role="status" data-testid="add-email-banner"
      className="mb-6 bg-warning/15 border border-warning rounded-2xl p-4 text-sm text-foreground">
      <p className="font-medium">Додайте email</p>
      <p className="mt-1">Без підтвердженого email не можна додавати оголошення, писати повідомлення та подавати заявку дилера.</p>
      <Link href="/me/security"
        className="mt-2 inline-flex min-h-11 items-center bg-accent hover:bg-accent/90 text-accent-foreground font-medium px-4 rounded-lg">
        Додати email
      </Link>
    </div>
  );
}

function DeletionBanner({ date }: { date: string }) {
  return (
    <div role="status" data-testid="deletion-banner"
      className="mb-6 bg-destructive/10 border border-destructive/40 rounded-2xl p-4 text-sm text-destructive">
      <p className="font-medium">Акаунт буде видалено {formatDate(date)}</p>
      <p className="mt-1">До цієї дати видалення можна скасувати.</p>
      <Link href="/me/data"
        className="inline-block mt-2 bg-destructive hover:bg-destructive/90 text-destructive-foreground font-medium px-4 py-1.5 rounded-lg">
        Скасувати видалення
      </Link>
    </div>
  );
}

function CabinetGroups({ groups, feedUnseen }: { groups: CabinetGroup[]; feedUnseen: number }) {
  return (
    <div className="space-y-6">
      {groups.map(sec => (
        <section key={sec.id}>
          <h2 className="text-sm font-medium text-muted-foreground mb-2">{sec.title}</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            {sec.items.map(item => {
              const Icon = item.icon;
              const Tile = item.external ? 'a' : Link;
              return (
                <Tile key={item.href} href={item.href}
                  className="bg-card border border-border rounded-xl p-4 flex items-center gap-3 hover:border-link/40 transition-colors group">
                  <Icon className="size-5 shrink-0 text-link" strokeWidth={ICON_STROKE} aria-hidden="true" />
                  <div className="min-w-0">
                    <p className="font-medium text-foreground group-hover:text-link transition-colors">
                      {item.title}
                      {item.badge === 'feed' && feedUnseen > 0 && (
                        <CountBadge count={feedUnseen} text={newRequestsCount(feedUnseen)} className="ml-2" />
                      )}
                    </p>
                    <p className="text-sm text-muted-foreground">{item.desc}</p>
                  </div>
                </Tile>
              );
            })}
          </div>
        </section>
      ))}
    </div>
  );
}

export default function MeDashboard({ sections }: { sections: SiteSections }) {
  const { user, loading, logout } = useRequireAuth();
  const { feed } = useUnreadCounts();

  if (loading || !user) return <LoadingState />;

  const accountTypes = accountTypesWithProfile(user);
  const { own: mainGroups, other: otherGroups } = cabinetMenu({ ...sections, user }, accountTypes);

  const declared = (user.account_types ?? []).flatMap(type => (type === 'private' ? [] : [DECLARED_TYPE_LABELS[type]]));
  const postingClosedForSeller = !sections.flags.social
    && (accountTypes.includes('dealer') || accountTypes.includes('importer'));
  const roleLabel = ROLE_LABELS[user.role];

  return (
    <div className="max-w-3xl mx-auto">
      {user.deletion_scheduled_for && <DeletionBanner date={user.deletion_scheduled_for} />}
      {!user.is_email_verified && (user.email ? <VerifyEmailBanner /> : <AddEmailBanner />)}
      <div className="bg-card border border-border rounded-2xl p-6 mb-6">
        <div className="flex items-center gap-4">
          <Link href="/me/profile" aria-label="Фото профілю" className="shrink-0 rounded-full">
            <Avatar name={ownDisplayName(user)} url={user.avatar_url} size={56} eager />
          </Link>
          <div className="min-w-0 wrap-anywhere">
            <h1 className="font-medium text-foreground text-lg">{accountName(user)}</h1>
            {user.email && <p className="text-muted-foreground text-sm">{user.email}</p>}
            {declared.length > 0 && (
              <p className="text-muted-foreground text-sm">
                Ви вказали: {declared.join(', ')} · <Link href="/me/profile" className="text-link underline">Змінити</Link>
              </p>
            )}
            {(roleLabel || user.is_verified_dealer) && (
              <div className="flex flex-wrap gap-2 mt-1">
                {roleLabel && (
                  <span className="text-xs bg-link/10 text-link px-2 py-0.5 rounded font-medium">{roleLabel}</span>
                )}
                {user.is_verified_dealer && (
                  <span className="text-xs bg-success/10 text-success px-2 py-0.5 rounded font-medium">✓ {VERIFIED_DEALER_LABEL}</span>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {postingClosedForSeller && (
        <p className="mb-6 bg-card border border-border rounded-2xl p-4 text-sm text-foreground">
          Самостійна подача оголошень поки закрита. Маєте авто на продаж або хочете співпрацювати?{' '}
          <Link href="/contacts" className="font-medium text-link underline">Напишіть нам</Link>
        </p>
      )}

      <CabinetGroups groups={mainGroups} feedUnseen={feed} />

      {otherGroups.length > 0 && (
        <details className="mt-6">
          <summary className="min-h-11 cursor-pointer rounded-md py-3 text-sm font-medium text-foreground focus-visible:outline-2 focus-visible:outline-ring">
            Інші розділи
          </summary>
          <div className="pt-2">
            <CabinetGroups groups={otherGroups} feedUnseen={feed} />
          </div>
        </details>
      )}

      <button onClick={logout} className="mt-6 w-full border border-input hover:border-destructive/40 hover:text-destructive text-muted-foreground py-2 rounded-xl text-sm transition-colors">
        Вийти
      </button>
    </div>
  );
}
