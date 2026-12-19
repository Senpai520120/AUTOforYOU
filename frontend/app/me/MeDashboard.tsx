'use client';
import { useRequireAuth } from '@/lib/use-require-auth';
import Link from 'next/link';
import { useState } from 'react';
import { resendErrorText, resendVerificationEmail } from '@/lib/email-verify';
import { formatDeletionDate } from '@/lib/deletion';
import LoadingState from '@/components/ui/LoadingState';
import { useC2C } from '@/components/c2c/C2CProvider';
import { flagsFrom, sectionsFor, visibleSections } from '@/lib/sections';
import {
  Bell, Briefcase, Calculator, ClipboardList, FolderOpen, Handshake, Heart, Inbox, Lock,
  MessageSquare, Package, Receipt, Search, Send, Ship, User, Wrench, type LucideIcon,
} from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

type MenuItem = { href: string; icon: LucideIcon; title: string; desc: string };
type Section = { title: string; items: MenuItem[] };

// Groups and icons of the cabinet tiles; which tiles are visible is decided by lib/sections.ts (13.11, 13.14).
const GROUPS: { title: string; hrefs: string[] }[] = [
  { title: 'Робота', hrefs: ['/broker/leads'] },
  { title: 'Купівля', hrefs: ['/me/favorites', '/me/saved-searches', '/me/calculations', '/me/leads', '/me/messages', '/me/shipments'] },
  { title: 'Продаж', hrefs: ['/me/local-listings', '/me/deals', '/me/payments', '/me/trusted-shops', '/b2b', '/dealers/apply'] },
  { title: 'Акаунт', hrefs: ['/me/profile', '/me/notifications', '/me/telegram', '/me/security', '/me/data'] },
];
const ICONS: Record<string, LucideIcon> = {
  '/broker/leads': Inbox, '/me/favorites': Heart, '/me/saved-searches': Search, '/me/calculations': Calculator,
  '/me/leads': Inbox, '/me/messages': MessageSquare, '/me/shipments': Ship, '/me/local-listings': ClipboardList,
  '/me/deals': Handshake, '/me/payments': Receipt, '/me/trusted-shops': Wrench, '/b2b': Package,
  '/dealers/apply': Briefcase, '/me/profile': User, '/me/notifications': Bell, '/me/telegram': Send,
  '/me/security': Lock, '/me/data': FolderOpen,
};

const ROLE_LABELS: Record<string, string> = {
  buyer: 'Покупець',
  dealer: 'Перекупник',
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
      <p className="font-semibold">Підтвердіть email</p>
      <p className="mt-1">Без підтвердження не можна додавати оголошення, писати повідомлення та подавати заявку дилера.</p>
      {state === 'sent' ? (
        <p className="mt-2 font-semibold">Лист надіслано. Перевірте пошту.</p>
      ) : (
        <button type="button" onClick={resend} disabled={state === 'sending'}
          className="mt-2 bg-accent hover:bg-accent/90 disabled:opacity-60 text-accent-foreground font-semibold px-4 py-1.5 rounded-lg">
          Надіслати ще раз
        </button>
      )}
      {state === 'error' && <p className="mt-2 text-destructive">{msg}</p>}
    </div>
  );
}

function DeletionBanner({ date }: { date: string }) {
  return (
    <div role="status" data-testid="deletion-banner"
      className="mb-6 bg-destructive/10 border border-destructive/40 rounded-2xl p-4 text-sm text-destructive">
      <p className="font-semibold">Акаунт буде видалено {formatDeletionDate(date)}</p>
      <p className="mt-1">До цієї дати видалення можна скасувати.</p>
      <Link href="/me/data"
        className="inline-block mt-2 bg-destructive hover:bg-destructive/90 text-destructive-foreground font-semibold px-4 py-1.5 rounded-lg">
        Скасувати видалення
      </Link>
    </div>
  );
}

/** Прапорці модулів із серверних налаштувань (app/me/page.tsx); закрито за замовчуванням. */
export interface MeModules {
  lots: boolean;
  dealers: boolean;
  shipments: boolean;
  b2b: boolean;
}
const MODULES_CLOSED: MeModules = { lots: false, dealers: false, shipments: false, b2b: false };

export default function MeDashboard({ modules = MODULES_CLOSED }: { modules?: MeModules }) {
  const { user, loading, logout } = useRequireAuth();
  const c2c = useC2C();

  if (loading || !user) return <LoadingState />;

  // Плитки кабінету — lib/sections.ts (13.11): прапорці C2C, модулів, оплати і роль в одному місці.
  const visible = sectionsFor(
    visibleSections(flagsFrom(c2c, modules.lots, modules.dealers, modules.shipments, modules.b2b), user, { landings: false, howItWorks: false, about: false }),
    'cabinet',
  );
  const toItem = (i: (typeof visible)[number]): MenuItem => ({ href: i.href, icon: ICONS[i.href] ?? FolderOpen, title: i.label, desc: i.desc ?? '' });
  const grouped = new Set(GROUPS.flatMap(g => g.hrefs));
  const ungrouped = visible.filter(i => !grouped.has(i.href)).map(toItem);
  const sections: Section[] = GROUPS
    .map(g => ({ title: g.title, items: visible.filter(i => g.hrefs.includes(i.href)).map(toItem) }))
    .map(sec => (sec.title === 'Акаунт' ? { ...sec, items: [...ungrouped, ...sec.items] } : sec))
    .filter(sec => sec.items.length > 0);

  return (
    <div className="max-w-3xl mx-auto">
      {user.deletion_scheduled_for && <DeletionBanner date={user.deletion_scheduled_for} />}
      {!user.is_email_verified && <VerifyEmailBanner />}
      <div className="bg-card border border-border rounded-2xl p-6 mb-6">
        <div className="flex items-center gap-4">
          <div className="w-14 h-14 bg-link/10 rounded-full flex items-center justify-center text-2xl font-bold text-link">
            {user.email[0].toUpperCase()}
          </div>
          <div>
            <h1 className="font-bold text-foreground text-lg">{user.first_name || user.email}</h1>
            <p className="text-muted-foreground text-sm">{user.email}</p>
            <div className="flex gap-2 mt-1">
              <span className="text-xs bg-link/10 text-link px-2 py-0.5 rounded font-semibold">
                {ROLE_LABELS[user.role] ?? 'Покупець'}
              </span>
              {user.is_verified_dealer && (
                <span className="text-xs bg-success/10 text-success px-2 py-0.5 rounded font-semibold">✓ Верифіковано</span>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="space-y-6">
        {sections.map(sec => (
          <section key={sec.title}>
            <h2 className="text-sm font-semibold text-muted-foreground mb-2">{sec.title}</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              {sec.items.map(item => {
                const Icon = item.icon;
                return (
                  <Link key={item.href} href={item.href}
                    className="bg-card border border-border rounded-xl p-4 flex items-center gap-3 hover:shadow-md hover:border-link/40 transition-all group">
                    <Icon className="size-5 shrink-0 text-link" strokeWidth={ICON_STROKE} aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="font-semibold text-foreground group-hover:text-link transition-colors">{item.title}</p>
                      <p className="text-sm text-muted-foreground">{item.desc}</p>
                    </div>
                  </Link>
                );
              })}
            </div>
          </section>
        ))}
      </div>

      <button onClick={logout} className="mt-6 w-full border border-input hover:border-destructive/40 hover:text-destructive text-muted-foreground py-2 rounded-xl text-sm transition-colors">
        Вийти
      </button>
    </div>
  );
}
