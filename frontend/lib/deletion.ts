export const FLASH_KEY = 'flash_message';

/** A message for the next page, after a navigation or a full reload (the tab's sessionStorage). */
export function setFlash(text: string) {
  try {
    window.sessionStorage.setItem(FLASH_KEY, text);
  } catch {
    // private mode without sessionStorage — we just do not show the message.
  }
}
