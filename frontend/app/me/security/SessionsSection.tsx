'use client';
import { useCallback, useEffect, useState } from 'react';
import { apiDelete, apiGet, apiPost } from '@/api/client';
import { Badge } from '@/components/shadcn/badge';
import { Button } from '@/components/shadcn/button';
import { timeAgo } from '@/lib/format';

const PATH = '/api/v1/auth/me/sessions/';

interface Session {
  id: number;
  device: string;
  last_seen_at: string;
  current: boolean;
}

export function SessionsSection({ onLogoutAll }: { onLogoutAll: () => Promise<void> }) {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [error, setError] = useState('');
  const [done, setDone] = useState('');

  const load = useCallback(() => apiGet<Session[]>(PATH).then(setSessions), []);
  useEffect(() => {
    load().catch(() => setError('Не вдалося завантажити список сесій.'));
  }, [load]);

  const run = async (action: () => Promise<unknown>, message: string, failure: string) => {
    setError(''); setDone('');
    try {
      await action();
      await load();
      setDone(message);
    } catch {
      setError(failure);
    }
  };

  const end = (session: Session) => run(
    () => apiDelete(`${PATH}${session.id}/`), 'Сесію завершено.', 'Не вдалося завершити сесію. Спробуйте ще раз.',
  );
  const endOthers = () => run(
    () => apiPost(`${PATH}end-others/`), 'Інші сесії завершено.', 'Не вдалося завершити сесії. Спробуйте ще раз.',
  );
  const exitAll = async () => {
    setError(''); setDone('');
    try {
      await onLogoutAll();
    } catch {
      setError('Не вдалося вийти на всіх пристроях. Спробуйте ще раз.');
    }
  };

  return (
    <section aria-labelledby="sessions-title" className="bg-card border border-border rounded-2xl p-6">
      <h2 id="sessions-title" className="text-lg font-medium text-foreground mb-2">Сесії</h2>
      <p className="text-sm text-muted-foreground mb-4">
        Пристрої, на яких виконано вхід. Якщо чогось не впізнаєте, завершіть сесію та змініть пароль.
      </p>
      <ul className="divide-y divide-border mb-4">
        {sessions.map((session) => (
          <li key={session.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
            <div>
              <p className="text-sm font-medium text-foreground">
                {session.device} {session.current && <Badge variant="secondary">Цей пристрій</Badge>}
              </p>
              <p className="text-sm text-muted-foreground">Активність: {timeAgo(session.last_seen_at)}</p>
            </div>
            {!session.current && (
              <Button type="button" variant="outline" size="sm" onClick={() => end(session)}
                aria-label={`Завершити сесію: ${session.device}`}>
                Завершити сесію
              </Button>
            )}
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="text-destructive text-sm mb-2">{error}</p>}
      {done && <p role="status" className="text-success text-sm mb-2">{done}</p>}
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" onClick={endOthers}>Завершити всі інші сесії</Button>
        <Button type="button" variant="outline" onClick={exitAll}>Вийти на всіх пристроях</Button>
      </div>
    </section>
  );
}
