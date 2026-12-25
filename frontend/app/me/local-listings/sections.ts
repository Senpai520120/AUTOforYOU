import { MY_LISTING_SECTIONS, type MyListingSection } from '@/api/local';

/** 9.14: the label of a tab and what an empty one tells to do next. */
export const SECTIONS: Record<MyListingSection, {
  label: string; emptyTitle: string; emptyHint: string; emptyAction?: { label: string; href: string };
}> = {
  current: {
    label: 'Поточні',
    emptyTitle: 'Оголошень ще немає',
    emptyHint: 'Подання безкоштовне. Продані та завершені оголошення — у вкладці «Архів».',
    emptyAction: { label: 'Подати перше оголошення', href: '/local/new' },
  },
  active: {
    label: 'Активні',
    emptyTitle: 'Активних оголошень немає',
    emptyHint: 'Подайте нове оголошення або поверніть приховане в каталог.',
    emptyAction: { label: 'Подати оголошення', href: '/local/new' },
  },
  pending: {
    label: 'На модерації',
    emptyTitle: 'Нічого не чекає на перевірку',
    emptyHint: 'Тут з’являються нові та змінені оголошення, поки їх перевіряє модератор.',
  },
  rejected: {
    label: 'Відхилені',
    emptyTitle: 'Відхилених немає',
    emptyHint: 'Якщо модератор відхилить або заблокує оголошення, причина буде тут.',
  },
  draft: {
    label: 'Чернетки',
    emptyTitle: 'Чернеток немає',
    emptyHint: 'Незавершене оголошення з’явиться тут.',
    emptyAction: { label: 'Подати оголошення', href: '/local/new' },
  },
  hidden: {
    label: 'Приховані',
    emptyTitle: 'Прихованих немає',
    emptyHint: 'Приховане оголошення не видно в каталозі, його можна будь-коли показати знову.',
  },
  archive: {
    label: 'Архів',
    emptyTitle: 'Архів порожній',
    emptyHint: 'Тут будуть продані, завершені та видалені оголошення.',
  },
};

export const isSection = (value: string | null): value is MyListingSection =>
  (MY_LISTING_SECTIONS as readonly string[]).includes(value ?? '');
