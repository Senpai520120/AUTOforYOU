/** 4.11: «brought from the USA» is the seller's statement - the badge promises no verification. */
export default function UsaBadge() {
  return (
    <span data-testid="usa-badge" className="inline-block rounded-sm bg-link/10 px-1.5 py-0.5 text-xs font-medium text-link">
      Пригнано зі США · VIN вказано · зі слів продавця
    </span>
  );
}
