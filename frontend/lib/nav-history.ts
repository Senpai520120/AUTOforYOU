let navigated = false;

/** Called by the tracker of the layout on a move from one page of the site to another. */
export function markNavigated(): void {
  navigated = true;
}

/**
 * Whether «back» stays inside the site. The Navigation API knows it exactly; older browsers fall back to what
 * this document has seen: a client-side move, or a referrer of the same origin.
 */
export function hasSiteHistory(): boolean {
  const navigation = (window as Window & { navigation?: { canGoBack: boolean } }).navigation;
  if (navigation) return navigation.canGoBack;
  return navigated || (window.history.length > 1 && document.referrer.startsWith(`${window.location.origin}/`));
}
