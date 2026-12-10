// Єдине місце, де вирішується «що видно» (задача 13.11): шапка, мобільне меню, підвал, головна, кабінет.
// Чиста функція без серверних імпортів: працює і в серверних, і в клієнтських компонентах, і в unit-тестах.
// Серверну заборону (requireModule, права API) вона НЕ замінює: це лише приховування пунктів у UI.
import type { C2CFlags } from '@/lib/c2c-flags';
import { ABOUT_LABEL, CATALOG_LABEL, FAQ_LABEL, HOW_IT_WORKS_LABEL, LANDING_INDEX_LABEL } from '@/lib/labels';

export type SectionPlace = 'header' | 'mobile' | 'footer' | 'home' | 'cabinet';

/** Прапорці з налаштувань сайту (джерело правди — .env бекенда). */
export interface SectionFlags {
  /** Розділ «Каталог Україна» (c2c_enabled). */
  c2cEnabled: boolean;
  /** Переписка, угоди, збережені пошуки, мої оголошення: лише в повному режимі C2C. */
  c2cSocial: boolean;
  /** Каталог лотів (lots_enabled). */
  lotsEnabled: boolean;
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
}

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
}

interface SectionDef extends Section {
  /** Умова показу; без неї пункт видно завжди. */
  when?: (c: { flags: SectionFlags; user: SectionUser | null; content: SectionContent }) => boolean;
}

const isBroker = (u: SectionUser | null) => !!u && (u.role === 'broker' || !!u.is_admin_role);

/** Порядок у масиві = порядок у кожному місці показу. */
const SECTIONS: SectionDef[] = [
  { id: 'catalog', href: '/ua', label: CATALOG_LABEL, places: ['header', 'mobile', 'home'], className: 'text-accent', when: c => c.flags.c2cEnabled },
  { id: 'how-it-works', href: '/how-it-works', label: HOW_IT_WORKS_LABEL, places: ['footer', 'home'], when: c => c.content.howItWorks },
  { id: 'prigon', href: '/prigon', label: LANDING_INDEX_LABEL, places: ['header', 'mobile', 'footer'], when: c => c.content.landings },
  { id: 'about', href: '/about', label: ABOUT_LABEL, places: ['footer'], when: c => c.content.about },
  { id: 'faq', href: '/how-it-works#faq-block-title', label: FAQ_LABEL, places: ['footer'], when: c => c.content.howItWorks },
  { id: 'lots', href: '/listings', label: 'Лоти', places: ['header', 'mobile'], when: c => c.flags.lotsEnabled },
  // role приходить із сервера й клієнтом не змінюється; реальний доступ перевіряє API (403).
  { id: 'broker-leads', href: '/broker/leads', label: 'Заявки', places: ['header', 'mobile'], when: c => isBroker(c.user) },
  { id: 'cabinet-broker-leads', href: '/broker/leads', label: 'Заявки', places: ['cabinet'], icon: '📥', desc: 'Заявки клієнтів і їх статуси', when: c => isBroker(c.user) },
  { id: 'cabinet-profile', href: '/me/profile', label: 'Профіль', places: ['cabinet'], icon: '👤', desc: 'Ім\'я, прізвище, телефон' },
  { id: 'cabinet-notifications', href: '/me/notifications', label: 'Сповіщення', places: ['cabinet'], icon: '🔔', desc: 'Сповіщення про оголошення та повідомлення' },
  { id: 'cabinet-messages', href: '/me/messages', label: 'Повідомлення', places: ['cabinet'], icon: '💬', desc: 'Переписка по оголошеннях', when: c => c.flags.c2cSocial },
  { id: 'cabinet-favorites', href: '/me/favorites', label: 'Обране', places: ['cabinet'], icon: '♥', desc: 'Збережені оголошення' },
  { id: 'cabinet-saved-searches', href: '/me/saved-searches', label: 'Збережені пошуки', places: ['cabinet'], icon: '🔍', desc: 'Сповіщення про нові авто', when: c => c.flags.c2cSocial },
  { id: 'cabinet-local-listings', href: '/me/local-listings', label: 'Мої оголошення', places: ['cabinet'], icon: '📋', desc: 'Каталог Україна — мої авто', when: c => c.flags.c2cSocial },
  { id: 'cabinet-deals', href: '/me/deals', label: 'Угоди та відгуки', places: ['cabinet'], icon: '🤝', desc: 'Підтвердження продажу і відгуки', when: c => c.flags.c2cSocial },
  { id: 'cabinet-leads', href: '/me/leads', label: 'Мої заявки', places: ['cabinet'], icon: '📨', desc: 'Заявки брокеру та їх статус' },
  { id: 'cabinet-calculations', href: '/me/calculations', label: 'Мої розрахунки', places: ['cabinet'], icon: '🧮', desc: 'Історія калькуляцій' },
  { id: 'cabinet-trusted-shops', href: '/me/trusted-shops', label: 'Мої партнери', places: ['cabinet'], icon: '🔧', desc: 'СТО, маляри, запчастини' },
  { id: 'cabinet-security', href: '/me/security', label: 'Безпека', places: ['cabinet'], icon: '🔒', desc: 'Зміна пароля, вихід на всіх пристроях' },
  { id: 'cabinet-telegram', href: '/me/telegram', label: 'Прив\'язати Telegram', places: ['cabinet'], icon: '✈️', desc: 'Отримуйте сповіщення у Telegram' },
  { id: 'cabinet-data', href: '/me/data', label: 'Мої дані', places: ['cabinet'], icon: '🗂️', desc: 'Завантажити копію даних, видалити акаунт' },
];

/** Усі видимі пункти для поточних прапорців, ролі й контенту (у всіх місцях показу). */
export function visibleSections(flags: SectionFlags, user: SectionUser | null, content: SectionContent): Section[] {
  return SECTIONS
    .filter(s => !s.when || s.when({ flags, user, content }))
    .map(s => ({ id: s.id, href: s.href, label: s.label, places: s.places, className: s.className, icon: s.icon, desc: s.desc }));
}

/** Пункти конкретного місця показу, у порядку масиву. */
export function sectionsFor(sections: Section[], place: SectionPlace): Section[] {
  return sections.filter(s => s.places.includes(place));
}

/** Прапорці з C2CFlags (контекст/сервер) і lots_enabled. */
export function flagsFrom(c2c: Pick<C2CFlags, 'enabled' | 'social'>, lotsEnabled: boolean): SectionFlags {
  return { c2cEnabled: c2c.enabled, c2cSocial: c2c.social, lotsEnabled };
}

/** Прапорці зі «сирих» налаштувань сайту (серверні компоненти без C2CFlags). null = усе закрито. */
export function flagsFromSettings(
  s: { c2c_enabled?: boolean; c2c_public_posting_enabled?: boolean; lots_enabled?: boolean } | null,
): SectionFlags {
  const c2cEnabled = s?.c2c_enabled === true;
  return {
    c2cEnabled,
    c2cSocial: c2cEnabled && s?.c2c_public_posting_enabled === true,
    lotsEnabled: s?.lots_enabled === true,
  };
}
