export const FLASH_KEY = 'flash_message';

/** Повідомлення для наступної сторінки після повного перезавантаження (sessionStorage вкладки). */
export function setFlash(text: string) {
  try {
    window.sessionStorage.setItem(FLASH_KEY, text);
  } catch {
    // приватний режим без sessionStorage — повідомлення просто не покажемо
  }
}
