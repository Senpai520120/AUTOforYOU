import type { FaqEntry } from '@/lib/types';
import { FAQ_LABEL } from '@/lib/labels';

interface Props {
  items: FaqEntry[];
  testId?: string;
}

/**
 * FAQ on native <details>: works without JS. The answer text is output as React text
 * (escaped), line breaks via whitespace-pre-line. HTML from the admin is not interpreted.
 */
export default function FaqBlock({ items, testId = 'faq-block' }: Props) {
  if (items.length === 0) return null;
  return (
    <section aria-labelledby={`${testId}-title`} data-testid={testId} className="mt-10">
      <h2 id={`${testId}-title`} className="text-xl font-medium text-foreground mb-4">{FAQ_LABEL}</h2>
      <div className="space-y-2">
        {items.map((item, i) => (
          <details key={i} data-testid="faq-item" className="bg-card border border-border rounded-xl px-4 py-3">
            <summary className="cursor-pointer font-medium text-foreground">{item.question}</summary>
            <p className="mt-2 text-sm text-muted-foreground whitespace-pre-line">{item.answer}</p>
          </details>
        ))}
      </div>
    </section>
  );
}
