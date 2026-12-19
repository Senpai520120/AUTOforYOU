import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';

export interface RouteStep {
  title: ReactNode;
  meta?: ReactNode;
  text?: ReactNode;
}

interface Props {
  steps: RouteStep[];
  /** `responsive` turns the vertical route into a horizontal one from `lg` up (home page). */
  layout?: 'vertical' | 'responsive';
  /** Heading level of each step title: h2 on a page about the process, h3 inside a home section. */
  titleAs?: 'h2' | 'h3';
  listTestId?: string;
  itemTestId?: string;
}

/**
 * Site signature (docs/design/UNSLOP_REDESIGN.md): import steps drawn as a route line with stops,
 * auction -> US port -> EU port -> Ukraine. The last stop is the destination and carries the accent.
 * Pure CSS, no motion: the line is a 1px rule, stops are 12px rings.
 */
export default function RouteSteps({ steps, layout = 'vertical', titleAs: Title = 'h3', listTestId, itemTestId }: Props) {
  const wide = layout === 'responsive';
  return (
    <ol className={cn('relative', wide ? 'grid gap-8 lg:grid-cols-4 lg:gap-6' : 'space-y-8')} data-testid={listTestId}>
      {steps.map((step, i) => {
        const last = i === steps.length - 1;
        return (
          <li key={i} data-testid={itemTestId} className={cn('relative pl-8', wide && 'lg:pl-0 lg:pt-8')}>
            {!last && (
              <span
                aria-hidden="true"
                className={cn(
                  'absolute left-[5px] top-4 -bottom-8 w-px bg-input',
                  wide && 'lg:left-4 lg:-right-6 lg:top-[5px] lg:bottom-auto lg:h-px lg:w-auto',
                )}
              />
            )}
            <span
              aria-hidden="true"
              className={cn(
                'absolute left-0 top-1 size-3 rounded-full border-2',
                wide && 'lg:top-0',
                last ? 'border-foreground bg-accent' : 'border-foreground bg-background',
              )}
            />
            <Title className="text-base font-medium text-foreground">
              <span className="mr-2 tabular-nums text-muted-foreground">{i + 1}</span>
              {step.title}
            </Title>
            {step.meta && <p className="mt-1 text-sm tabular-nums text-muted-foreground">{step.meta}</p>}
            {step.text && <p className="mt-2 max-w-prose text-sm text-muted-foreground whitespace-pre-line">{step.text}</p>}
          </li>
        );
      })}
    </ol>
  );
}
