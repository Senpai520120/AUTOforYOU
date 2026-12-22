import type { Meta, StoryObj } from '@storybook/nextjs-vite';
import FooterView from './FooterView';

const PARTNER = 'Послугу пригону надає партнер, а не AUTOforYOU';

const meta = {
  title: 'Layout/Footer',
  component: FooterView,
  parameters: { layout: 'fullscreen' },
} satisfies Meta<typeof FooterView>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Filled: Story = {
  args: {
    tagline: 'Авто з аукціонів США під ключ · Каталог Україна',
    columns: [
      { title: 'Покупцям', links: [{ href: '/prigon', label: 'Пригон авто з США' }, { href: '/calculator', label: 'Калькулятор вартості' }, { href: '/ua', label: 'Каталог Україна' }] },
      { title: 'Продавцям', links: [{ href: '/sell', label: 'Продати авто' }] },
      { title: 'Дилерам', links: [{ href: '/dealers/apply', label: 'Стати дилером' }] },
      { title: 'Компанія', links: [{ href: '/about', label: 'Про нас' }] },
    ],
    telegram: [{ href: 'https://t.me/test_channel', label: 'Канал' }, { href: 'https://t.me/test_bot', label: 'Бот' }],
    requisites: ['ФОП Тестовий Власник, код 1234567890', 'support@example.test', '+380000000000'],
    partnerText: PARTNER,
  },
};

/** API down or nothing filled in: no empty columns and no empty requisites row. */
export const Minimal: Story = {
  args: {
    tagline: 'Авто з аукціонів США під ключ',
    columns: [{ title: 'Покупцям', links: [{ href: '/calculator', label: 'Калькулятор вартості' }] }, { title: 'Дилерам', links: [] }],
    telegram: [],
    requisites: [],
    partnerText: PARTNER,
  },
};
