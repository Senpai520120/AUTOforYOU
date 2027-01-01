'use client';
import { useRequireAuth } from '@/lib/use-require-auth';
import Link from 'next/link';
import { useState } from 'react';
import { resendErrorText, resendVerificationEmail } from '@/lib/email-verify';
import LoadingState from '@/components/ui/LoadingState';
import { visibleLinks, type SiteSections } from '@/lib/sections';
import {
  BadgeCheck, Bell, Bookmark, Calculator, ClipboardList, Flag, FolderOpen, Handshake, Heart, History, Inbox, Lock,
  MessageSquare, Package, Receipt, Search, Send, ShieldCheck, Store, Ship, User, Wrench, Hammer, ListChecks, Megaphone, type LucideIcon,
} from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';
import {
  ACCOUNT_MENU_LABELS, DEALER_APPLY_LABEL, DEALER_PAGE_LABEL, DECLARED_TYPE_LABELS, NAV_MENU_LABELS, TRUSTED_SHOPS_LABEL,
  VERIFIED_DEALER_LABEL,
} from '@/lib/labels';
import { accountTypesWithProfile, cabinetGroupOrder, isForAccountTypes, type CabinetGroupId } from '@/lib/cabinet';
import CountBadge from '@/components/ui/CountBadge';
import { newRequestsCount } from '@/lib/plural';
import { useFeedUnseen } from '@/lib/useFeedUnseen';
import type { AccountType } from '@/lib/types';
import { accountName, formatDate } from '@/lib/format';

type MenuItem = {
  href: string; icon: LucideIcon; title: string; desc: string; forTypes?: AccountType[];
  badge?: { count: number; text: string };
  /** Served by Django: a Next link would first ask Next for a page it does not have. */
  external?: boolean;
};
type Section = { id: CabinetGroupId; title: string; items: MenuItem[] };

// Only real roles get a badge: a buyer and a self-declared type are not a status.
const ROLE_LABELS: Record<string, string> = {
  broker: 'Брокер',
  moderator: 'Модератор',
  admin: 'Адмін',
};

/** Selling: everybody but a person who only offers services. */
const SELLERS: AccountType[] = ['private', 'dealer', 'importer'];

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

function CabinetGroups({ groups }: { groups: Section[] }) {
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
                      {!!item.badge?.count && <CountBadge {...item.badge} className="ml-2" />}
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
  const accountTypes = user ? accountTypesWithProfile(user) : [];
  const isMaster = accountTypes.includes('master');
  const unseen = useFeedUnseen(isMaster && sections.flags.serviceFeed);

  if (loading || !user) return <LoadingState />;

  const groups: Section[] = [
    {
      id: 'work',
      title: 'Робота',
      items: [
        { href: '/broker/leads', icon: Inbox, title: 'Заявки', desc: 'Заявки клієнтів і їх статуси' },
        { href: '/admin/', icon: ShieldCheck, title: 'Адмін-панель', desc: 'Перевірка й дані за вашою роллю, окремий вхід', external: true },
      ],
    },
    {
      id: 'import',
      title: 'Пригон з США',
      items: [
        { href: '/calculator', icon: Calculator, title: NAV_MENU_LABELS.calculator, desc: 'Ціна під ключ: аукціон, доставка, розмитнення' },
        { href: '/me/calculations', icon: History, title: 'Мої розрахунки', desc: 'Історія калькуляцій' },
        { href: '/me/leads', icon: Inbox, title: ACCOUNT_MENU_LABELS.leads, desc: 'Заявки брокеру та їх статус' },
        { href: '/me/shipments', icon: Ship, title: 'Мої контейнери', desc: 'Де зараз ваше авто' },
        { href: '/b2b', icon: Package, title: 'Оптові лоти', desc: 'Для перевірених дилерів' },
      ],
    },
    {
      id: 'ua',
      title: 'Авто в Україні',
      items: [
        { href: '/me/local-listings', icon: ClipboardList, title: 'Мої оголошення', desc: 'Авто, які ви продаєте', forTypes: SELLERS },
        { href: '/me/dealer-page', icon: Store, title: DEALER_PAGE_LABEL, desc: 'Назва, логотип і контакти вашого салону' },
        { href: '/me/messages', icon: MessageSquare, title: 'Повідомлення', desc: 'Переписка по оголошеннях' },
        { href: '/me/favorites', icon: Heart, title: 'Обране', desc: 'Збережені оголошення' },
        { href: '/me/saved-searches', icon: Search, title: 'Збережені пошуки', desc: 'Сповіщення про нові авто' },
        { href: '/me/deals', icon: Handshake, title: 'Угоди та відгуки', desc: 'Підтвердження продажу і відгуки', forTypes: SELLERS },
        { href: '/me/payments', icon: Receipt, title: 'Платежі', desc: 'Історія оплат послуг', forTypes: SELLERS },
      ],
    },
    {
      id: 'services',
      title: 'Мої послуги',
      items: isMaster ? [
        { href: '/me/master-requests', icon: Inbox, title: ACCOUNT_MENU_LABELS.masterRequests, desc: 'Прийняти, відхилити, закрити' },
        {
          href: '/me/master-requests/feed', icon: Megaphone, title: ACCOUNT_MENU_LABELS.requestFeed, desc: 'Заявки клієнтів у вашому місті',
          badge: { count: unseen, text: newRequestsCount(unseen) },
        },
        { href: '/me/master', icon: Hammer, title: 'Профіль майстра', desc: 'Ваші послуги, ціни та роботи в каталозі' },
      ] : [
        { href: '/me/master', icon: Hammer, title: 'Стати майстром', desc: 'Додайте свої послуги в каталог і отримуйте заявки' },
      ],
    },
    {
      id: 'repair',
      title: 'Ремонт і сервіс',
      items: [
        { href: '/me/service-requests', icon: ListChecks, title: 'Мої заявки майстрам', desc: 'Ремонт і догляд за авто' },
        { href: '/me/masters', icon: Bookmark, title: 'Мої майстри', desc: 'Збережені майстри та СТО' },
        { href: '/me/trusted-shops', icon: Wrench, title: TRUSTED_SHOPS_LABEL, desc: 'Особистий записник: СТО, маляри, запчастини' },
      ],
    },
    {
      id: 'account',
      title: 'Акаунт',
      items: [
        { href: '/me/profile', icon: User, title: 'Профіль', desc: 'Ім\'я, прізвище, телефон' },
        { href: '/me/notifications', icon: Bell, title: 'Сповіщення', desc: 'Сповіщення про оголошення та повідомлення' },
        { href: '/me/complaints', icon: Flag, title: 'Мої скарги', desc: 'Стан скарг, які ви подали' },
        { href: '/me/telegram', icon: Send, title: 'Прив\'язати Telegram', desc: 'Отримуйте сповіщення у Telegram' },
        { href: '/me/security', icon: Lock, title: 'Безпека', desc: 'Зміна пароля, вихід на всіх пристроях' },
        { href: '/me/data', icon: FolderOpen, title: 'Мої дані', desc: 'Завантажити копію даних, видалити акаунт' },
        { href: '/dealers/apply', icon: BadgeCheck, title: DEALER_APPLY_LABEL, desc: 'Заявка на статус перевіреного дилера', forTypes: ['dealer', 'importer'] },
      ],
    },
  ];
  const ordered = cabinetGroupOrder(accountTypes)
    .map(id => groups.find(g => g.id === id)!)
    .map(g => ({ ...g, items: visibleLinks(g.items, { ...sections, user }) }));
  const pick = (own: boolean) => ordered
    .map(g => ({ ...g, items: g.items.filter(i => isForAccountTypes(i.forTypes, accountTypes) === own) }))
    .filter(g => g.items.length > 0);
  const mainGroups = pick(true);
  const otherGroups = pick(false);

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
          <div className="w-14 h-14 bg-link/10 rounded-full flex items-center justify-center text-2xl font-medium text-link">
            {accountName(user)[0].toUpperCase()}
          </div>
          <div>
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

      <CabinetGroups groups={mainGroups} />

      {otherGroups.length > 0 && (
        <details className="mt-6">
          <summary className="min-h-11 cursor-pointer rounded-md py-3 text-sm font-medium text-foreground focus-visible:outline-2 focus-visible:outline-ring">
            Інші розділи
          </summary>
          <div className="pt-2">
            <CabinetGroups groups={otherGroups} />
          </div>
        </details>
      )}

      <button onClick={logout} className="mt-6 w-full border border-input hover:border-destructive/40 hover:text-destructive text-muted-foreground py-2 rounded-xl text-sm transition-colors">
        Вийти
      </button>
    </div>
  );
}
