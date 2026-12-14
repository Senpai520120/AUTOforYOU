/**
 * Серверні адреси (задача 7.3). `server-only`: імпорт з клієнтського компонента ламає збірку,
 * тож внутрішня адреса бекенду (http://backend:8000) не потрапить у бандл браузера.
 */
import 'server-only';
import { API_URL } from './config';

/** Адреса API для рендеру на сервері (у Docker — http://backend:8000), інакше та сама, що й для браузера. */
export const INTERNAL_API_URL = (process.env.INTERNAL_API_URL ?? '').trim().replace(/\/+$/, '') || API_URL;

/**
 * Заголовки серверного запиту до backend (задача 12.4). `X-Internal-SSR-Key` виключає SSR-запит з анонімного
 * ліміту (інакше всі відвідувачі, чиї сторінки рендеряться на сервері, діляться одним лічильником за IP контейнера).
 * Ключ додається ЛИШЕ коли задано INTERNAL_API_URL (внутрішня docker-мережа): без нього INTERNAL_API_URL
 * підставляється зовнішня адреса, і ключ не повинен іти мережею на чужий хост. Значення читається на льоту
 * (runtime) і нікуди не логується. Імпортувати можна лише з серверного коду (`server-only`).
 */
export function internalHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const key = (process.env.INTERNAL_SSR_KEY ?? '').trim();
  const internal = (process.env.INTERNAL_API_URL ?? '').trim() !== '';
  return key && internal ? { ...extra, 'X-Internal-SSR-Key': key } : { ...extra };
}
