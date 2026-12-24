/** 9.19: a dealer the site works with. A mark of cooperation, never a statement about a car. */
export const PARTNER_LABEL = 'Партнер AUTOforYOU';
export const PARTNER_HINT = 'Позначка співпраці з AUTOforYOU. Це не перевірка автомобіля.';

export default function PartnerBadge({ explain = false }: { explain?: boolean }) {
  const badge = (
    <span data-testid="partner-badge" title={PARTNER_HINT}
      className="inline-block rounded-sm bg-accent px-1.5 py-0.5 text-xs font-medium text-accent-foreground">
      {PARTNER_LABEL}
    </span>
  );
  if (!explain) return badge;
  return (
    <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
      {badge}
      <span className="text-xs text-muted-foreground">{PARTNER_HINT}</span>
    </span>
  );
}
