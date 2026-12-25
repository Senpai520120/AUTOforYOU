/**
 * For a message that replaces the form or the block with the focus: `ref={focusOnMount} tabIndex={-1}`. Without it the
 * focus falls to the top of the page and a screen reader says nothing. The function is stable, so it runs once.
 */
export const focusOnMount = (el: HTMLElement | null) => { el?.focus(); };
