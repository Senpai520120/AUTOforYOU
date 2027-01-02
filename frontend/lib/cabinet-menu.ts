/**
 * The sections of the cabinet, one list for the tiles of `/me`, the side panel and the icons of the menus.
 * Which links are shown at all is decided by lib/sections.ts.
 */
import {
  BadgeCheck, Bell, Bookmark, Calculator, ClipboardList, Flag, FolderOpen, Hammer, Handshake, Heart, History, Inbox,
  LayoutDashboard, ListChecks, Lock, Megaphone, MessageSquare, Package, Receipt, Search, Send, ShieldCheck, Ship,
  Store, User, Wrench, type LucideIcon,
} from 'lucide-react';
import { cabinetGroupOrder, isForAccountTypes, type CabinetGroupId } from '@/lib/cabinet';
import { ACCOUNT_MENU_LABELS, DEALER_APPLY_LABEL, DEALER_PAGE_LABEL, NAV_MENU_LABELS, TRUSTED_SHOPS_LABEL } from '@/lib/labels';
import { visibleLinks, type SectionContext } from '@/lib/sections';
import type { UnreadCounts } from '@/lib/unread-counts';
import type { AccountType } from '@/lib/types';

export interface CabinetItem {
  href: string;
  icon: LucideIcon;
  title: string;
  desc: string;
  forTypes?: AccountType[];
  /** Which counter belongs to the section. */
  badge?: keyof UnreadCounts;
  /** Served by Django: a Next link would first ask Next for a page it does not have. */
  external?: boolean;
}

export interface CabinetGroup {
  id: CabinetGroupId;
  title: string;
  items: CabinetItem[];
}

export const CABINET_HOME = { href: '/me', icon: LayoutDashboard, title: ACCOUNT_MENU_LABELS.dashboard };

/** Selling: everybody but a person who only offers services. */
const SELLERS: AccountType[] = ['private', 'dealer', 'importer'];

const allGroups = (isMaster: boolean): CabinetGroup[] => [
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
      { href: '/me/messages', icon: MessageSquare, title: 'Повідомлення', desc: 'Переписка по оголошеннях', badge: 'messages' },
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
      { href: '/me/master-requests/feed', icon: Megaphone, title: ACCOUNT_MENU_LABELS.requestFeed, desc: 'Заявки клієнтів у вашому місті', badge: 'feed' },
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
      { href: '/me/notifications', icon: Bell, title: 'Сповіщення', desc: 'Сповіщення про оголошення та повідомлення', badge: 'notifications' },
      { href: '/me/complaints', icon: Flag, title: 'Мої скарги', desc: 'Стан скарг, які ви подали' },
      { href: '/me/telegram', icon: Send, title: 'Прив\'язати Telegram', desc: 'Отримуйте сповіщення у Telegram' },
      { href: '/me/security', icon: Lock, title: 'Безпека', desc: 'Зміна пароля, вихід на всіх пристроях' },
      { href: '/me/data', icon: FolderOpen, title: 'Мої дані', desc: 'Завантажити копію даних, видалити акаунт' },
      { href: '/dealers/apply', icon: BadgeCheck, title: DEALER_APPLY_LABEL, desc: 'Заявка на статус перевіреного дилера', forTypes: ['dealer', 'importer'] },
    ],
  },
];

/** The icon of a section of the cabinet, for the menus that name it in their own words. */
export function cabinetIcon(href: string): LucideIcon {
  // A master sees every address there is.
  return [CABINET_HOME, ...allGroups(true).flatMap(g => g.items)].find(i => i.href === href)!.icon;
}

/** The shown sections in the order of the account types: the person's own ones and the folded rest. */
export function cabinetMenu(context: SectionContext, accountTypes: AccountType[]): { own: CabinetGroup[]; other: CabinetGroup[] } {
  const groups = allGroups(accountTypes.includes('master'));
  const ordered = cabinetGroupOrder(accountTypes)
    .map(id => groups.find(g => g.id === id)!)
    .map(g => ({ ...g, items: visibleLinks(g.items, context) }));
  const pick = (own: boolean) => ordered
    .map(g => ({ ...g, items: g.items.filter(i => isForAccountTypes(i.forTypes, accountTypes) === own) }))
    .filter(g => g.items.length > 0);
  return { own: pick(true), other: pick(false) };
}

/** Where the side panel is shown: a path and everything under it. */
export const SIDEBAR_PATHS = ['/me'];

const isWithin = (pathname: string, path: string) => pathname === path || pathname.startsWith(`${path}/`);

export const hasSidebar = (pathname: string) => SIDEBAR_PATHS.some(path => isWithin(pathname, path));

/** One current item: the longest address the page is under. The cabinet's own page is not under anything. */
export function currentHref(pathname: string, hrefs: string[]): string | undefined {
  return hrefs
    .filter(href => (href === CABINET_HOME.href ? pathname === href : isWithin(pathname, href)))
    .sort((a, b) => b.length - a.length)[0];
}

export const SIDEBAR_COOKIE = 'cabinet_sidebar';
const COLLAPSED = 'collapsed';
const YEAR_SECONDS = 365 * 24 * 60 * 60;

export const isCollapsedCookie = (value: string | undefined) => value === COLLAPSED;

/** The same preference in the browser. */
export const isSidebarCollapsed = () => document.cookie.split('; ').includes(`${SIDEBAR_COOKIE}=${COLLAPSED}`);

/** Only the folded panel is remembered: expanded is the default and needs no cookie. */
export function rememberSidebar(collapsed: boolean) {
  const value = collapsed ? `${COLLAPSED}; max-age=${YEAR_SECONDS}` : '; max-age=0';
  document.cookie = `${SIDEBAR_COOKIE}=${value}; path=/; SameSite=Lax`;
}
