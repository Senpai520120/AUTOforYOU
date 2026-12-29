/**
 * An explanation above the sign-in/sign-up form when the person came from an action that needs an account
 * (10.25, 9.75).
 * No promises about terms or prices: only the reason why the sign-in is shown, and that registration is free.
 */
const REASONS: { path: string; testId: string; action: string }[] = [
  { path: '/local/new', testId: 'listing-submit-notice', action: 'подати оголошення' },
  { path: '/dealers/apply', testId: 'dealer-apply-notice', action: 'подати заявку на статус дилера' },
  { path: '/services/request', testId: 'service-request-notice', action: 'опублікувати заявку для майстрів' },
];

/** From an ad a guest is sent here by «Написати», the heart or a complaint. */
const AD_PAGE = /^\/local\/\d+(\?|$)/;
const AD_REASON = { testId: 'listing-action-notice', action: 'написати продавцю або зберегти оголошення' };

export default function LoginReasonNotice({ next }: { next: string }) {
  const reason = REASONS.find(({ path }) => next === path || next.startsWith(`${path}?`))
    ?? (AD_PAGE.test(next) ? AD_REASON : undefined);
  if (!reason) return null;
  return (
    <p data-testid={reason.testId}
      className="mb-4 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2 text-sm text-foreground">
      Щоб {reason.action}, увійдіть або зареєструйтесь. Реєстрація безкоштовна.
    </p>
  );
}
