import { serverGetAuthed } from '@/lib/server-api';
import type { User } from '@/lib/types';
import { getSiteSettings } from '@/lib/site-settings';
import MeDashboard from './MeDashboard';

// serverGetAuthed читає cookie відвідувача — сторінку не можна пререндерити й кешувати.
export const dynamic = 'force-dynamic';

export default async function MePage() {
  // Перевірка авторизованого SSR (задача 1.4): сервер бачить сесію з cookie `access`.
  // Сам кабінет поки рендериться на клієнті; на SSR переводять задачі, яким це треба (2.9).
  const ssrUser = await serverGetAuthed<User>('/api/v1/auth/profile/');
  // Прапорці модулів — з тих самих налаштувань, що й шапка (кеш 60 с, без додаткового запиту з браузера).
  const settings = await getSiteSettings();
  return (
    <div data-ssr-auth={ssrUser ? 'user' : 'guest'}>
      <MeDashboard modules={{
        lots: settings?.lots_enabled === true,
        dealers: settings?.dealers_enabled === true,
        shipments: settings?.shipments_enabled === true,
        b2b: settings?.b2b_enabled === true,
      }} />
    </div>
  );
}
