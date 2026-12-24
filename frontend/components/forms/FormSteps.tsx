import { Check } from 'lucide-react';
import { ICON_STROKE } from '@/lib/utils';

export interface FormStep {
  key: string;
  /** Id of the heading the step leads to. */
  id: string;
  label: string;
  done: boolean;
}

/** Stages of a long one-page form: where the user is and what is already filled. */
export default function FormSteps({ steps, current }: { steps: FormStep[]; current: string }) {
  return (
    <nav aria-label="Кроки оголошення">
      <ol className="flex flex-wrap gap-2">
        {steps.map((step, i) => (
          <li key={step.key}>
            <a href={`#${step.id}`} aria-current={step.key === current ? 'step' : undefined}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-border px-3 text-sm text-muted-foreground hover:bg-muted aria-[current=step]:border-foreground aria-[current=step]:font-medium aria-[current=step]:text-foreground">
              {step.done
                ? <Check className="size-4 shrink-0 text-success" strokeWidth={ICON_STROKE} aria-hidden="true" />
                : <span aria-hidden="true">{i + 1}</span>}
              {step.label}
              {step.done && <span className="sr-only">(заповнено)</span>}
            </a>
          </li>
        ))}
      </ol>
    </nav>
  );
}
