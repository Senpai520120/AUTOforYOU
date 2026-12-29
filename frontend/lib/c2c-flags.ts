// The client-safe part (without server imports): C2CProvider is a client component (task 7.3).
/** Flags of the «Оголошення по Україні» section (task 6.7). */
export interface C2CFlags {
  /** The section is visible (catalog, card, phone for an authorized user). */
  enabled: boolean;
  /** Posting is open to everyone. false with enabled=true = the «seed» mode. */
  postingEnabled: boolean;
  /** Creating payments (promotion) is open. */
  paymentsEnabled: boolean;
  /**
   * Messaging, deals, favorites/complaints for C2C, saved searches. Open only in the full mode
   * (the backend returns 404 for them in «seed»), so the UI hides them behind the same condition.
   */
  social: boolean;
}

export const C2C_CLOSED: C2CFlags = { enabled: false, postingEnabled: false, paymentsEnabled: false, social: false };
