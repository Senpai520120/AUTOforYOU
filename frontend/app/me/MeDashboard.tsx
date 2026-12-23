'use client';
import { useRequireAuth } from '@/lib/use-require-auth';
import Link from 'next/link';
import { useState } from 'react';
import { resendErrorText, resendVerificationEmail } from '@/lib/email-verify';
import { formatDeletionDate } from '@/lib/deletion';
import LoadingState from '@/components/ui/LoadingState';
import { visibleLinks, type SiteSections } from '@/lib/sections';
import {
  BadgeCheck, Bell, Calculator, ClipboardList, FolderOpen, Handshake, Heart, Inbox, Lock,
  MessageSquare, Package, Receipt, Search, Send, Ship, User, Wrench, Hammer, ListChecks, type LucideIcon,
} from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';
import { DEALER_APPLY_LABEL } from '@/lib/labels';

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

function DeletionBanner({ date }: { date: string }) {
  return (
    <div role="status" data-testid="deletion-banner"
      className="mb-6 bg-destructive/10 border border-destructive/40 rounded-2xl p-4 text-sm text-destructive">
      <p className="font-medium">Акаунт буде видалено {formatDeletionDate(date)}</p>
      <p className="mt-1">До цієї дати видалення можна скасувати.</p>
      <Link href="/me/data"
        className="inline-block mt-2 bg-destructive hover:bg-destructive/90 text-destructive-foreground font-medium px-4 py-1.5 rounded-lg">
        Скасувати видалення
      </Link>
    </div>
  );
}

export default function MeDashboard({ sections }: { sections: SiteSections }) {
  const { user, loading, logout } = useRequireAuth();

  if (loading || !user) return <LoadingState />;

  const groups: Section[] = [
    {
      title: 'Робота',
      items: [{ href: '/broker/leads', icon: Inbox, title: 'Заявки', desc: 'Заявки клієнтів і їх статуси' }],
    },
    {
      title: 'Купівля',
      items: [
        { href: '/me/favorites', icon: Heart, title: 'Обране', desc: 'Збережені оголошення' },
        { href: '/me/saved-searches', icon: Search, title: 'Збережені пошуки', desc: 'Сповіщення про нові авто' },
        { href: '/me/calculations', icon: Calculator, title: 'Мої розрахунки', desc: 'Історія калькуляцій' },
        { href: '/me/leads', icon: Inbox, title: 'Мої заявки', desc: 'Заявки брокеру та їх статус' },
        { href: '/me/shipments', icon: Ship, title: 'Мої контейнери', desc: 'Де зараз ваше авто' },
        { href: '/b2b', icon: Package, title: 'Оптові лоти', desc: 'Для перевірених дилерів' },
        { href: '/me/service-requests', icon: ListChecks, title: 'Мої заявки майстрам', desc: 'Ремонт і догляд за авто' },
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
      title: 'Послуги',
      items: [
        { href: '/me/master', icon: Hammer, title: 'Профіль майстра', desc: 'Ваші послуги, ціни та роботи в каталозі' },
        { href: '/me/master-requests', icon: Inbox, title: 'Заявки від клієнтів', desc: 'Прийняти, відхилити, закрити' },
      ],
    },
    {
      title: 'Акаунт',
      items: [
        { href: '/dealers/apply', icon: BadgeCheck, title: DEALER_APPLY_LABEL, desc: 'Заявка на статус перевіреного дилера' },
        { href: '/me/profile', icon: User, title: 'Профіль', desc: 'Ім\'я, прізвище, телефон' },
        { href: '/me/notifications', icon: Bell, title: 'Сповіщення', desc: 'Сповіщення про оголошення та повідомлення' },
        { href: '/me/telegram', icon: Send, title: 'Прив\'язати Telegram', desc: 'Отримуйте сповіщення у Telegram' },
        { href: '/me/security', icon: Lock, title: 'Безпека', desc: 'Зміна пароля, вихід на всіх пристроях' },
        { href: '/me/data', icon: FolderOpen, title: 'Мої дані', desc: 'Завантажити копію даних, видалити акаунт' },
      ],
    },
  ];
  const visibleGroups = groups
    .map(g => ({ ...g, items: visibleLinks(g.items, { ...sections, user }) }))
    .filter(g => g.items.length > 0);

  return (
    <div className="max-w-3xl mx-auto">
      {user.deletion_scheduled_for && <DeletionBanner date={user.deletion_scheduled_for} />}
      {!user.is_email_verified && <VerifyEmailBanner />}
      <div className="bg-card border border-border rounded-2xl p-6 mb-6">
        <div className="flex items-center gap-4">
          <div className="w-14 h-14 bg-link/10 rounded-full flex items-center justify-center text-2xl font-medium text-link">
            {user.email[0].toUpperCase()}
          </div>
          <div>
            <h1 className="font-medium text-foreground text-lg">{user.first_name || user.email}</h1>
            <p className="text-muted-foreground text-sm">{user.email}</p>
            <div className="flex gap-2 mt-1">
              <span className="text-xs bg-link/10 text-link px-2 py-0.5 rounded font-medium">
                {ROLE_LABELS[user.role] ?? 'Покупець'}
              </span>
              {user.is_verified_dealer && (
                <span className="text-xs bg-success/10 text-success px-2 py-0.5 rounded font-medium">✓ Верифіковано</span>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="space-y-6">
        {visibleGroups.map(sec => (
          <section key={sec.title}>
            <h2 className="text-sm font-medium text-muted-foreground mb-2">{sec.title}</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              {sec.items.map(item => {
                const Icon = item.icon;
                return (
                  <Link key={item.href} href={item.href}
                    className="bg-card border border-border rounded-xl p-4 flex items-center gap-3 hover:border-link/40 transition-colors group">
                    <Icon className="size-5 shrink-0 text-link" strokeWidth={ICON_STROKE} aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="font-medium text-foreground group-hover:text-link transition-colors">{item.title}</p>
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
