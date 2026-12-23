import type { Meta, StoryObj } from '@storybook/nextjs-vite';
import NumbersStrip from './NumbersStrip';

const meta = { title: 'Home/NumbersStrip', component: NumbersStrip } satisfies Meta<typeof NumbersStrip>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Filled: Story = {
  args: { numbers: [{ label: 'Курс НБУ', value: '0.00 грн/$' }, { label: 'Оголошень у каталозі', value: '0' }] },
};
export const Empty: Story = { args: { numbers: [] } };
