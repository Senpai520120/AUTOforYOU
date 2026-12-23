export interface HomeNumber {
  label: string;
  value: string;
}

/** Dark strip under the hero with figures from the API (13.17); no figures = no strip. */
export default function NumbersStrip({ numbers }: { numbers: HomeNumber[] }) {
  if (numbers.length === 0) return null;
  return (
    <dl data-on-dark data-testid="home-numbers"
      className="flex flex-wrap gap-x-12 gap-y-4 rounded-xl bg-header px-6 py-5 text-header-foreground">
      {numbers.map(n => (
        <div key={n.label} className="flex flex-col-reverse">
          <dt className="text-sm text-header-foreground/70">{n.label}</dt>
          <dd className="text-2xl font-medium tabular-nums">{n.value}</dd>
        </div>
      ))}
    </dl>
  );
}
