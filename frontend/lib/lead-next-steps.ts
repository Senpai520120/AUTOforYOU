// Apart from LeadSuccess.tsx: a server component cannot call a function of a client module.
const MAX_STEPS = 6;

/** Кроки «що далі»: по рядку, порожні відкидаються, максимум 6. */
export function parseNextSteps(raw: string | undefined | null): string[] {
  return (raw ?? '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean).slice(0, MAX_STEPS);
}
