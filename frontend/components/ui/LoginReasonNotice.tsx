/**
 * Пояснення над формою входу/реєстрації, коли людина прийшла з дії, якій потрібен акаунт (10.25, 9.75).
 * Без обіцянок щодо строків і цін: лише причина, чому показано вхід, і що реєстрація безкоштовна.
 */
const REASONS: { path: string; testId: string; action: string }[] = [
  { path: '/local/new', testId: 'listing-submit-notice', action: 'подати оголошення' },
  { path: '/dealers/apply', testId: 'dealer-apply-notice', action: 'подати заявку на статус дилера' },
  { path: '/services/request', testId: 'service-request-notice', action: 'опублікувати заявку для майстрів' },
];

export default function LoginReasonNotice({ next }: { next: string }) {
  const reason = REASONS.find(({ path }) => next === path || next.startsWith(`${path}?`));
  if (!reason) return null;
  return (
    <p data-testid={reason.testId}
      className="mb-4 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2 text-sm text-foreground">
      Щоб {reason.action}, увійдіть або зареєструйтесь. Реєстрація безкоштовна.
    </p>
  );
}
