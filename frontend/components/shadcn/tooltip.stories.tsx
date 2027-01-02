import type { Meta, StoryObj } from '@storybook/nextjs-vite';
import { Button } from './button';
import { Tooltip, TooltipContent, TooltipTrigger } from './tooltip';

const meta = { title: 'shadcn/Tooltip', component: Tooltip } satisfies Meta<typeof Tooltip>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Open: Story = {
  render: () => (
    <div className="p-16">
      <Tooltip open>
        <TooltipTrigger asChild>
          <Button variant="outline">Наведіть</Button>
        </TooltipTrigger>
        <TooltipContent side="right">Підказка</TooltipContent>
      </Tooltip>
    </div>
  ),
};
