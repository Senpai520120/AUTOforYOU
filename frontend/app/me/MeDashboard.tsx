'use client';
import { useRequireAuth } from '@/lib/use-require-auth';
import Link from 'next/link';
import { useState } from 'react';
import { resendErrorText, resendVerificationEmail } from '@/lib/email-verify';
import { formatDeletionDate } from '@/lib/deletion';
import LoadingState from '@/components/ui/LoadingState';
import { useC2C } from '@/components/c2c/C2CProvider';
import {
  Bell, Calculator, ClipboardList, FolderOpen, Handshake, Heart, Inbox, Lock,
  MessageSquare, Receipt, Search, Send, User, Wrench, type LucideIcon,
} from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

type MenuItem = { href: string; icon: LucideIcon; title: string; desc: string };
type Section = { title: string; items: MenuItem[] };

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

export default function MeDashboard() {
  const { user, loading, logout } = useRequireAuth();
  const c2c = useC2C();

  if (loading || !user) return <LoadingState />;

  // Плитки C2C (переписка, збережені пошуки, мої оголошення, угоди) — лише коли розділ і подача відкриті.
  const C2C_ONLY = ['/me/messages', '/me/saved-searches', '/me/local-listings', '/me/deals'];
  const sections: Section[] = [
    {
      title: 'Купівля',
      items: [
        { href: '/me/favorites', icon: Heart, title: 'Обране', desc: 'Збережені оголошення' },
        { href: '/me/saved-searches', icon: Search, title: 'Збережені пошуки', desc: 'Сповіщення про нові авто' },
        { href: '/me/calculations', icon: Calculator, title: 'Мої розрахунки', desc: 'Історія калькуляцій' },
        { href: '/me/leads', icon: Inbox, title: 'Мої заявки', desc: 'Заявки брокеру та їх статус' },
        { href: '/me/messages', icon: MessageSquare, title: 'Повідомлення', desc: 'Переписка по оголошеннях' },
      ],
    },
    {
      title: 'Продаж',
      items: [
        { href: '/me/local-listings', icon: ClipboardList, title: 'Мої оголошення', desc: 'Каталог Україна — мої авто' },
        { href: '/me/deals', icon: Handshake, title: 'Угоди та відгуки', desc: 'Підтвердження продажу і відгуки' },
        { href: '/me/payments', icon: Receipt, title: 'Платежі', desc: 'Історія оплат послуг' },
        { href: '/me/trusted-shops', icon: Wrench, title: 'Мої партнери', desc: 'СТО, маляри, запчастини' },
      ],
    },
    {
      title: 'Акаунт',
      items: [
        { href: '/me/profile', icon: User, title: 'Профіль', desc: 'Ім\'я, прізвище, телефон' },
        { href: '/me/notifications', icon: Bell, title: 'Сповіщення', desc: 'Сповіщення про оголошення та повідомлення' },
        { href: '/me/telegram', icon: Send, title: 'Прив\'язати Telegram', desc: 'Отримуйте сповіщення у Telegram' },
        { href: '/me/security', icon: Lock, title: 'Безпека', desc: 'Зміна пароля, вихід на всіх пристроях' },
        { href: '/me/data', icon: FolderOpen, title: 'Мої дані', desc: 'Завантажити копію даних, видалити акаунт' },
      ],
    },
  ];
  if (user.role === 'broker' || user.is_admin_role) {
    sections.unshift({
      title: 'Робота',
      items: [{ href: '/broker/leads', icon: Inbox, title: 'Заявки', desc: 'Заявки клієнтів і їх статуси' }],
    });
  }
  const visibleSections = sections
    .map(sec => ({
      ...sec,
      items: sec.items
        .filter(i => c2c.social || !C2C_ONLY.includes(i.href))
        // Платежі показуємо лише при ввімкненій оплаті (PAYMENTS_ENABLED)
        .filter(i => i.href !== '/me/payments' || c2c.paymentsEnabled),
    }))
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
        {visibleSections.map(sec => (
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
