import type { Meta, StoryObj } from '@storybook/nextjs-vite';
import HeaderView from './HeaderView';
import { sectionFlags } from '@/lib/sections';
import type { User } from '@/lib/types';

const user = { email: 'buyer@example.test', role: 'buyer', is_admin_role: false, is_verified_dealer: false } as User;

const meta = {
  title: 'Layout/Header',
  component: HeaderView,
  parameters: { layout: 'fullscreen', nextjs: { appDirectory: true, navigation: { pathname: '/ua' } } },
  args: {
    sections: {
      flags: sectionFlags({ c2c_enabled: true, c2c_public_posting_enabled: true }),
      content: { landings: true, howItWorks: true, about: true, customs: true, prices: true, cases: true, blog: true },
    },
    user: null,
    unreadMessages: 0,
    unreadNotifications: 0,
    onLogout: () => {},
  },
} satisfies Meta<typeof HeaderView>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Anonymous: Story = {};

export const IdentityUnknown: Story = { args: { identityUnknown: true } };

export const SignedIn: Story = { args: { user, unreadMessages: 2, unreadNotifications: 11 } };

export const Broker: Story = { args: { user: { ...user, email: 'broker@example.test', role: 'broker' } } };
