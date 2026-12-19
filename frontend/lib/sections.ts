// Єдине місце, де вирішується «що видно» (задача 13.11): шапка, мобільне меню, підвал, головна, кабінет.
// Чиста функція без серверних імпортів: працює і в серверних, і в клієнтських компонентах, і в unit-тестах.
// Серверну заборону (requireModule, права API) вона НЕ замінює: це лише приховування пунктів у UI.
import type { C2CFlags } from '@/lib/c2c-flags';
import { ABOUT_LABEL, CATALOG_LABEL, DEALERS_APPLY_LABEL, FOOTER_CALCULATOR_LABEL, SELL_LINK_LABEL, FAQ_LABEL, HOW_IT_WORKS_LABEL, LANDING_INDEX_LABEL } from '@/lib/labels';

export type SectionPlace = 'header' | 'mobile' | 'footer' | 'home' | 'cabinet';

/** Прапорці з налаштувань сайту (джерело правди — .env бекенда). */
export interface SectionFlags {
  /** Розділ «Каталог Україна» (c2c_enabled). */
  c2cEnabled: boolean;
  /** Переписка, угоди, збережені пошуки, мої оголошення: лише в повному режимі C2C. */
  c2cSocial: boolean;
  /** Каталог лотів (lots_enabled). */
  lotsEnabled: boolean;
  /** Модуль дилерів (dealers_enabled): `/dealers/apply` закрито requireModule(dealers). */
  dealersEnabled: boolean;
  /** Відстеження контейнерів (shipments_enabled): `/me/shipments` закрито requireModule(shipments). */
  shipmentsEnabled: boolean;
  /** B2B-дошка (b2b_enabled): `/b2b` закрито requireModule(b2b). */
  b2bEnabled: boolean;
  /** Оплата послуг (payments_enabled): плитка «Платежі» в кабінеті (4.9). */
  paymentsEnabled?: boolean;
}

/** Опублікований контент: пункт без контенту не показується (без 404 і порожніх сторінок). */
export interface SectionContent {
  /** Є опубліковані лендинги «Пригон [модель]». */
  landings: boolean;
  /** Опубліковано «Як працює пригон» + FAQ (ImportStep/FaqItem). */
  howItWorks: boolean;
  /** Заповнено about_text. */
  about: boolean;
}

export interface SectionUser {
  role?: string;
  is_admin_role?: boolean;
  is_verified_dealer?: boolean;
}

/** Колонки підвалу (задача 13.13). Порядок колонок = порядок у FOOTER_COLUMNS. */
export type FooterColumnId = 'buyers' | 'sellers' | 'dealers' | 'company';

export const FOOTER_COLUMNS: { id: FooterColumnId; title: string }[] = [
  { id: 'buyers', title: 'Покупцям' },
  { id: 'sellers', title: 'Продавцям' },
  { id: 'dealers', title: 'Дилерам' },
  { id: 'company', title: 'Компанія' },
];

export interface Section {
  id: string;
  href: string;
  label: string;
  places: SectionPlace[];
  /** Додатковий клас (акцент для розділу каталогу). */
  className?: string;
  /** Лише для плиток кабінету. */
  icon?: string;
  desc?: string;
  /** Колонка підвалу (для пунктів із місцем `footer`) і порядок усередині неї. */
  footerColumn?: FooterColumnId;
  footerOrder?: number;
}

interface SectionDef extends Section {
  /** Умова показу; без неї пункт видно завжди. */
  when?: (c: { flags: SectionFlags; user: SectionUser | null; content: SectionContent }) => boolean;
}

const isVerifiedDealer = (u: SectionUser | null) => !!u && u.is_verified_dealer === true;

const isBroker = (u: SectionUser | null) => !!u && (u.role === 'broker' || !!u.is_admin_role);

/** Порядок у масиві = порядок у кожному місці показу. */
const SECTIONS: SectionDef[] = [
  { id: 'catalog', href: '/ua', label: CATALOG_LABEL, places: ['header', 'mobile', 'footer', 'home'], className: 'text-accent', when: c => c.flags.c2cEnabled, footerColumn: 'buyers', footerOrder: 3 },
  { id: 'how-it-works', href: '/how-it-works', label: HOW_IT_WORKS_LABEL, places: ['footer', 'home'], when: c => c.content.howItWorks, footerColumn: 'buyers', footerOrder: 4 },
  { id: 'prigon', href: '/prigon', label: LANDING_INDEX_LABEL, places: ['header', 'mobile', 'footer'], when: c => c.content.landings, footerColumn: 'buyers', footerOrder: 1 },
  { id: 'calculator', href: '/calculator', label: FOOTER_CALCULATOR_LABEL, places: ['footer'], footerColumn: 'buyers', footerOrder: 2 },
  { id: 'about', href: '/about', label: ABOUT_LABEL, places: ['footer'], when: c => c.content.about, footerColumn: 'company', footerOrder: 1 },
  { id: 'faq', href: '/how-it-works#faq-block-title', label: FAQ_LABEL, places: ['footer'], when: c => c.content.howItWorks, footerColumn: 'buyers', footerOrder: 5 },
  // Сторінка /sell у sitemap лише при C2C: підвал веде на неї за тією ж умовою.
  { id: 'sell', href: '/sell', label: SELL_LINK_LABEL, places: ['footer'], when: c => c.flags.c2cEnabled, footerColumn: 'sellers', footerOrder: 1 },
  { id: 'dealers-apply', href: '/dealers/apply', label: DEALERS_APPLY_LABEL, places: ['footer'], when: c => c.flags.dealersEnabled, footerColumn: 'dealers', footerOrder: 1 },
  { id: 'lots', href: '/listings', label: 'Лоти', places: ['header', 'mobile'], when: c => c.flags.lotsEnabled },
  // role приходить із сервера й клієнтом не змінюється; реальний доступ перевіряє API (403).
  { id: 'broker-leads', href: '/broker/leads', label: 'Заявки', places: ['header', 'mobile'], when: c => isBroker(c.user) },
  { id: 'cabinet-broker-leads', href: '/broker/leads', label: 'Заявки', places: ['cabinet'], icon: '📥', desc: 'Заявки клієнтів і їх статуси', when: c => isBroker(c.user) },
  { id: 'cabinet-profile', href: '/me/profile', label: 'Профіль', places: ['cabinet'], icon: '👤', desc: 'Ім\'я, прізвище, телефон' },
  { id: 'cabinet-notifications', href: '/me/notifications', label: 'Сповіщення', places: ['cabinet'], icon: '🔔', desc: 'Сповіщення про оголошення та повідомлення' },
  { id: 'cabinet-messages', href: '/me/messages', label: 'Повідомлення', places: ['cabinet'], icon: '💬', desc: 'Переписка по оголошеннях', when: c => c.flags.c2cSocial },
  // Обране має сенс, лише коли є що зберігати: лоти або повний режим C2C (у «засіві» API відфільтровує C2C, список був би порожній).
  { id: 'cabinet-favorites', href: '/me/favorites', label: 'Обране', places: ['cabinet'], icon: '♥', desc: 'Збережені оголошення', when: c => c.flags.lotsEnabled || c.flags.c2cSocial },
  { id: 'cabinet-saved-searches', href: '/me/saved-searches', label: 'Збережені пошуки', places: ['cabinet'], icon: '🔍', desc: 'Сповіщення про нові авто', when: c => c.flags.c2cSocial },
  { id: 'cabinet-local-listings', href: '/me/local-listings', label: 'Мої оголошення', places: ['cabinet'], icon: '📋', desc: 'Каталог Україна — мої авто', when: c => c.flags.c2cSocial },
  { id: 'cabinet-deals', href: '/me/deals', label: 'Угоди та відгуки', places: ['cabinet'], icon: '🤝', desc: 'Підтвердження продажу і відгуки', when: c => c.flags.c2cSocial },
  { id: 'cabinet-leads', href: '/me/leads', label: 'Мої заявки', places: ['cabinet'], icon: '📨', desc: 'Заявки брокеру та їх статус' },
  { id: 'cabinet-calculations', href: '/me/calculations', label: 'Мої розрахунки', places: ['cabinet'], icon: '🧮', desc: 'Історія калькуляцій' },
  { id: 'cabinet-shipments', href: '/me/shipments', label: 'Мої контейнери', places: ['cabinet'], icon: '🚢', desc: 'Відстеження доставки авто', when: c => c.flags.shipmentsEnabled },
  // Лише верифікований дилер І b2b_enabled; сервер (requireModule + API) вирішує доступ незалежно від UI.
  { id: 'cabinet-b2b', href: '/b2b', label: 'B2B-дошка', places: ['cabinet'], icon: '📦', desc: 'Оптові лоти для верифікованих перекупників', when: c => c.flags.b2bEnabled && isVerifiedDealer(c.user) },
  { id: 'cabinet-dealers-apply', href: '/dealers/apply', label: DEALERS_APPLY_LABEL, places: ['cabinet'], icon: '🏷️', desc: 'Подати заявку на статус верифікованого дилера', when: c => c.flags.dealersEnabled && !!c.user && !isVerifiedDealer(c.user) },
  { id: 'cabinet-payments', href: '/me/payments', label: 'Платежі', places: ['cabinet'], icon: '🧾', desc: 'Історія оплат послуг', when: c => c.flags.paymentsEnabled === true },
  { id: 'cabinet-trusted-shops', href: '/me/trusted-shops', label: 'Мої партнери', places: ['cabinet'], icon: '🔧', desc: 'СТО, маляри, запчастини' },
  { id: 'cabinet-security', href: '/me/security', label: 'Безпека', places: ['cabinet'], icon: '🔒', desc: 'Зміна пароля, вихід на всіх пристроях' },
  { id: 'cabinet-telegram', href: '/me/telegram', label: 'Прив\'язати Telegram', places: ['cabinet'], icon: '✈️', desc: 'Отримуйте сповіщення у Telegram' },
  { id: 'cabinet-data', href: '/me/data', label: 'Мої дані', places: ['cabinet'], icon: '🗂️', desc: 'Завантажити копію даних, видалити акаунт' },
];

/** Усі видимі пункти для поточних прапорців, ролі й контенту (у всіх місцях показу). */
export function visibleSections(flags: SectionFlags, user: SectionUser | null, content: SectionContent): Section[] {
  return SECTIONS
    .filter(s => !s.when || s.when({ flags, user, content }))
    .map(s => ({ id: s.id, href: s.href, label: s.label, places: s.places, className: s.className, icon: s.icon, desc: s.desc, footerColumn: s.footerColumn, footerOrder: s.footerOrder }));
}

/** Пункти конкретного місця показу, у порядку масиву. */
export function sectionsFor(sections: Section[], place: SectionPlace): Section[] {
  return sections.filter(s => s.places.includes(place));
}

export interface FooterColumn {
  id: FooterColumnId;
  title: string;
  links: Section[];
}

/** Колонки підвалу з пунктів місця `footer`: порожня колонка не повертається. */
export function footerColumns(sections: Section[]): FooterColumn[] {
  const items = sectionsFor(sections, 'footer');
  return FOOTER_COLUMNS
    .map(col => ({
      ...col,
      links: items
        .filter(s => s.footerColumn === col.id)
        .sort((a, b) => (a.footerOrder ?? 0) - (b.footerOrder ?? 0)),
    }))
    .filter(col => col.links.length > 0);
}

/** Прапорці з C2CFlags (контекст/сервер), lots_enabled і dealers_enabled (шапка його не використовує). */
export function flagsFrom(
  c2c: Pick<C2CFlags, 'enabled' | 'social'> & Partial<Pick<C2CFlags, 'paymentsEnabled'>>,
  lotsEnabled: boolean,
  dealersEnabled = false,
  shipmentsEnabled = false,
  b2bEnabled = false,
): SectionFlags {
  return {
    c2cEnabled: c2c.enabled, c2cSocial: c2c.social, lotsEnabled, dealersEnabled, shipmentsEnabled, b2bEnabled,
    paymentsEnabled: c2c.paymentsEnabled === true,
  };
}

/** Прапорці зі «сирих» налаштувань сайту (серверні компоненти без C2CFlags). null = усе закрито. */
export function flagsFromSettings(
  s: { c2c_enabled?: boolean; c2c_public_posting_enabled?: boolean; lots_enabled?: boolean; dealers_enabled?: boolean; shipments_enabled?: boolean; b2b_enabled?: boolean; payments_enabled?: boolean } | null,
): SectionFlags {
  const c2cEnabled = s?.c2c_enabled === true;
  return {
    c2cEnabled,
    c2cSocial: c2cEnabled && s?.c2c_public_posting_enabled === true,
    lotsEnabled: s?.lots_enabled === true,
    dealersEnabled: s?.dealers_enabled === true,
    shipmentsEnabled: s?.shipments_enabled === true,
    b2bEnabled: s?.b2b_enabled === true,
    paymentsEnabled: s?.payments_enabled === true,
  };
}
