import type { Meta, StoryObj } from '@storybook/nextjs-vite';
import HomeHero from './HomeHero';

const meta = {
  title: 'Home/HomeHero',
  component: HomeHero,
  args: { c2c: true, fuelTypes: [{ value: 'petrol', label: 'Бензин', requires_battery: false }, { value: 'diesel', label: 'Дизель', requires_battery: false }] },
} satisfies Meta<typeof HomeHero>;
export default meta;
type Story = StoryObj<typeof meta>;

export const WithCatalog: Story = {};

/** C2C off: no tabs, the import form only. */
export const ImportOnly: Story = { args: { c2c: false } };
