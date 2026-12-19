import type { Meta, StoryObj } from '@storybook/nextjs-vite';
import FooterView from './FooterView';
import { footerColumns, visibleSections } from '@/lib/sections';

// Footer — async серверний компонент (читає API), тому story на презентаційну частину FooterView.
// Колонки будуються тією ж чистою функцією, що й у Footer.tsx.
const ALL_FLAGS = { c2cEnabled: true, c2cSocial: true, lotsEnabled: false, dealersEnabled: true, shipmentsEnabled: false, b2bEnabled: false };
const NO_FLAGS = { c2cEnabled: false, c2cSocial: false, lotsEnabled: false, dealersEnabled: false, shipmentsEnabled: false, b2bEnabled: false };
const filled = footerColumns(visibleSections(ALL_FLAGS, null, { landings: true, howItWorks: true, about: true }));
const empty = footerColumns(visibleSections(NO_FLAGS, null, { landings: false, howItWorks: false, about: false }));
const PARTNER = 'Послугу пригону надає партнер, а не AUTOforYOU.';

const meta = {
  title: 'Layout/Footer',
  component: FooterView,
  parameters: { layout: 'fullscreen' },
} satisfies Meta<typeof FooterView>;
export default meta;
type Story = StoryObj<typeof meta>;

/** Усі колонки, реквізити й Telegram заповнені. */
export const FilledRequisites: Story = {
  args: {
    columns: filled,
    requisites: ['ФОП Тестовий Власник, код 1234567890', 'support@example.test', '+380000000000', 'вул. Тестова, 1'],
    telegram: [
      { id: 'bot', label: 'Telegram-бот', href: 'https://t.me/test_bot' },
      { id: 'channel', label: 'Telegram-канал', href: 'https://t.me/test_channel' },
    ],
    tagline: 'Авто з аукціонів США під ключ · Каталог Україна',
    partnerText: PARTNER,
  },
};

/** Реквізитів, Telegram і необов'язкових розділів немає: порожні колонки й рядки не виводяться. */
export const EmptyRequisites: Story = {
  args: {
    columns: empty,
    requisites: [],
    telegram: [],
    tagline: 'Авто з аукціонів США під ключ',
    partnerText: PARTNER,
  },
};
