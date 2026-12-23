import type { Meta, StoryObj } from '@storybook/nextjs-vite';
import CalcExample from './CalcExample';
import type { LandingDetail } from '@/lib/types';

// Placeholder figures for the layout only.
const page = {
  slug: 'example', make: 'Make', model: 'Model',
  calculation: {
    is_estimate: true, is_demo: false, rates_valid_from: null, exchange_rate_date: '',
    total_usd: '0', total_uah: '0', applied_rates: {},
    breakdown: {
      auction_price_usd: '0', auction_fee_usd: '0', us_land_usd: '0', ocean_freight_usd: '0', eu_to_ua_usd: '0',
      excise_uah: '0', duty_usd: '0', duty_uah: '0', vat_uah: '0', pension_fund_uah: '0',
      ua_delivery_pending: true, broker_services_pending: true,
    },
  },
} as unknown as LandingDetail;

const meta = { title: 'Home/CalcExample', component: CalcExample, args: { page, demoNote: null } } satisfies Meta<typeof CalcExample>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Estimate: Story = {};
export const DemoTariffs: Story = {
  args: { page: { ...page, calculation: { ...page.calculation, is_demo: true } } },
};
