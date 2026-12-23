import { parseNextSteps } from '@/lib/lead-next-steps';
import type { SiteSettings } from '@/lib/types';

/** What happens after the request, next to the home form (13.27). Admin texts only; nothing filled = nothing shown. */
export default function LeadTerms({ settings }: { settings: SiteSettings | null }) {
  const hours = settings?.lead_response_hours;
  const steps = parseNextSteps(settings?.lead_next_steps);
  const partnerNote = settings?.partner_service_note?.trim();
  if (!hours && steps.length === 0 && !partnerNote) return null;
  return (
    <div data-testid="home-lead-terms" className="space-y-4 text-sm text-foreground">
      {!!hours && <p className="font-medium">Ми відповімо протягом {hours} год</p>}
      {steps.length > 0 && (
        <ol className="list-decimal space-y-1 pl-5">
          {steps.map((s, i) => <li key={i}>{s}</li>)}
        </ol>
      )}
      {partnerNote && <p className="whitespace-pre-line text-muted-foreground">{partnerNote}</p>}
    </div>
  );
}
