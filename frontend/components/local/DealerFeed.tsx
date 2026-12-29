'use client';
import { useEffect, useState } from 'react';
import { localApi, type DealerFeed as Feed, type FeedRun, type MyFeed } from '@/api/local';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import { ApiError, firstDataMessage, getErrorMessage } from '@/lib/errors';
import { formatDateTime } from '@/lib/format';
import { useSiteConfig } from '@/lib/use-site-config';
import ImportRows from './ImportRows';

const RUN_STATUS: Record<FeedRun['status'], { label: string; cls: string }> = {
  running: { label: 'Триває', cls: 'bg-muted text-foreground' },
  done: { label: 'Оновлено', cls: 'bg-success/10 text-success' },
  unchanged: { label: 'Файл не змінився', cls: 'bg-muted text-foreground' },
  failed: { label: 'Не вдалося', cls: 'bg-destructive/10 text-destructive' },
  refused: { label: 'Файл не застосовано', cls: 'bg-destructive/10 text-destructive' },
};
const NOTHING_CONFIRMED = { owns_file: false, agreed_to_rules: false, legal_confirmed: false };
/** The update runs in the background: how often and how many times the page asks whether it is over. */
const POLL_MS = 4000;
const POLLS_MAX = 30;

/** 400, 403 and 409 of these requests name the reason themselves. */
function failureText(err: unknown): string {
  if (err instanceof ApiError && [400, 403, 409].includes(err.status)) {
    return firstDataMessage(err.data) ?? getErrorMessage(err);
  }
  return getErrorMessage(err);
}

function runCounts(run: FeedRun): string {
  return [
    `рядків ${run.total}`, `створено ${run.created}`, `змінено ${run.updated}`, `приховано ${run.hidden}`,
    run.submitted > 0 && `надіслано на модерацію ${run.submitted}`,
    run.waiting_photos > 0 && `чекають на фото ${run.waiting_photos}`,
    run.problems > 0 && `із зауваженнями ${run.problems}`,
  ].filter(Boolean).join(', ');
}

function Runs({ runs }: { runs: FeedRun[] }) {
  if (runs.length === 0) {
    return <p className="text-sm text-muted-foreground">Оновлень ще не було. Перше почнеться протягом 10 хвилин.</p>;
  }
  return (
    <ul className="space-y-2">
      {runs.map(run => (
        <li key={run.id} data-testid="feed-run" className="space-y-1 rounded-lg border border-border bg-card p-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <time dateTime={run.started_at} className="text-muted-foreground">{formatDateTime(run.started_at)}</time>
            <span className={`rounded-sm px-2 py-0.5 text-xs font-medium ${RUN_STATUS[run.status].cls}`}>
              {RUN_STATUS[run.status].label}
            </span>
          </div>
          {run.total > 0 && <p className="text-foreground">{runCounts(run)}</p>}
          {run.error && <p className="break-words text-foreground">{run.error}</p>}
          {run.row_errors.length > 0 && (
            <details>
              <summary className="cursor-pointer text-link">Зауваження до рядків</summary>
              <div className="mt-2"><ImportRows rows={run.row_errors} /></div>
            </details>
          )}
        </li>
      ))}
    </ul>
  );
}

function FeedForm({ feed, busy, onSave }: {
  feed: Feed | null; busy: boolean; onSave: (url: string, submitNew: boolean) => void;
}) {
  const [url, setUrl] = useState(feed?.url ?? '');
  const [submitNew, setSubmitNew] = useState(feed?.submit_new ?? false);
  const [confirmed, setConfirmed] = useState(NOTHING_CONFIRMED);

  const tick = (name: keyof typeof NOTHING_CONFIRMED, label: React.ReactNode) => (
    <label className="flex cursor-pointer items-start gap-3 text-sm text-foreground">
      <input type="checkbox" required className="mt-0.5 h-4 w-4 rounded border-input" checked={confirmed[name]}
        onChange={event => setConfirmed({ ...confirmed, [name]: event.target.checked })} />
      <span>{label}</span>
    </label>
  );

  return (
    <form method="post" className="space-y-3" onSubmit={event => { event.preventDefault(); onSave(url.trim(), submitNew); }}>
      <div className="space-y-1">
        <label htmlFor="feed-url" className="block text-sm font-medium text-foreground">Адреса файлу CSV</label>
        <Input id="feed-url" type="url" required maxLength={1000} pattern="https://.*" autoComplete="off" spellCheck={false}
          placeholder="https://" title="Адреса, що починається з https://" aria-describedby="feed-url-hint"
          value={url} onChange={event => setUrl(event.target.value)} />
        <p id="feed-url-hint" className="text-xs text-muted-foreground">
          Адресу бачите лише ви та адміністратор сайту.
        </p>
      </div>
      <fieldset className="space-y-2 text-sm text-foreground">
        <legend className="mb-1 font-medium">Нові авто з файлу</legend>
        <label className="flex cursor-pointer items-start gap-3">
          <input type="radio" name="feed-new" className="mt-0.5 h-4 w-4" checked={!submitNew}
            onChange={() => setSubmitNew(false)} />
          <span>Залишати чернетками</span>
        </label>
        <label className="flex cursor-pointer items-start gap-3">
          <input type="radio" name="feed-new" className="mt-0.5 h-4 w-4" checked={submitNew}
            onChange={() => setSubmitNew(true)} />
          <span>Надсилати на модерацію, щойно ви додасте фото</span>
        </label>
      </fieldset>
      {tick('owns_file', 'Це мій файл, маю право на публікацію')}
      {tick('agreed_to_rules', (
        <>
          Погоджуюсь з <a href="/rules" target="_blank" className="text-link underline">правилами розміщення
          оголошень</a> та <a href="/terms" target="_blank" className="text-link underline">умовами використання</a>
        </>
      ))}
      {tick('legal_confirmed', 'Усі авто у файлі, зараз і надалі, не в розшуку, не в заставі, документи в наявності')}
      <Button type="submit" disabled={busy}>{feed ? 'Зберегти зміни' : 'Додати файл'}</Button>
    </form>
  );
}

/** 9.22: the dealer's own CSV file at an address the site keeps the ads in step with. */
export default function DealerFeed() {
  const enabled = useSiteConfig()?.dealer_feed_enabled === true;
  const [data, setData] = useState<MyFeed | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [removing, setRemoving] = useState(false);
  // The id of the newest run when «Оновити зараз» was pressed; undefined — nothing is awaited.
  const [awaited, setAwaited] = useState<number | null | undefined>(undefined);

  useEffect(() => {
    if (!enabled) return;
    localApi.myFeed().then(setData).catch(err => setError(failureText(err)));
  }, [enabled]);

  useEffect(() => {
    if (awaited === undefined) return;
    let polls = 0;
    const timer = setInterval(async () => {
      polls += 1;
      const fresh = await localApi.myFeed().catch(() => null);
      if (fresh) setData(fresh);
      const last = fresh?.runs[0];
      const over = last !== undefined && last.id !== awaited && last.status !== 'running';
      if (over || polls >= POLLS_MAX) {
        setAwaited(undefined);
        setMessage(over ? 'Готово: результат нижче.' : 'Оновлення ще триває. Відкрийте сторінку трохи пізніше.');
      }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [awaited]);

  if (!enabled) return null;

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await action();
    } catch (err) {
      setError(failureText(err));
    } finally {
      setBusy(false);
    }
  }

  const save = (url: string, submitNew: boolean) => run(async () => {
    setData(await localApi.saveFeed(url, submitNew));
    setMessage('Збережено. Перше оновлення почнеться протягом 10 хвилин або за кнопкою «Оновити зараз».');
  });

  const update = () => run(async () => {
    const newest = data?.runs[0]?.id ?? null;
    setData(await localApi.runFeed());
    setAwaited(newest);
    setMessage('Оновлюємо, це може тривати кілька хвилин…');
  });

  const remove = () => run(async () => {
    setRemoving(false);
    await localApi.deleteFeed();
    setData({ feed: null, runs: [] });
    setMessage('Файл прибрано. Оголошення залишилися.');
  });

  const feed = data?.feed ?? null;
  return (
    <section aria-labelledby="feed-title" className="mt-10 space-y-4 border-t border-border pt-6">
      <h2 id="feed-title" className="text-lg font-medium text-foreground">Оновлювати з файлу за адресою</h2>
      <div className="space-y-2 text-sm text-foreground">
        <p>
          Дайте адресу свого CSV-файлу, і раз на добу сайт звірятиме з ним ваші оголошення. Формат той самий, що в
          шаблоні вище, але колонка <code>external_id</code> обов&apos;язкова: за нею рядок знаходить своє оголошення.
        </p>
        <ul className="list-disc space-y-1 pl-5">
          <li>Нове авто у файлі стає новим оголошенням. Фото додаєте на сайті: з файлу вони не завантажуються.</li>
          <li>
            Змінене у файлі змінюється й на сайті, а новий опис чи помітно інша ціна знову проходять модерацію. Те, що
            ви виправили на сайті вручну, лишається, доки саме це поле не зміниться у файлі.
          </li>
          <li>
            Авто зникло з файлу: оголошення приховується, але не видаляється. Якщо файл порожній, пошкоджений або в
            ньому немає більше половини авто, нічого не приховуємо й повідомляємо вам.
          </li>
          <li>Оголошення, створені без цього файлу, а також продані й видалені вами, файл не змінює.</li>
        </ul>
      </div>

      {feed?.switched_off && (
        <p role="alert" className="rounded-lg border border-warning bg-warning/15 px-3 py-2 text-sm text-foreground">
          Оновлення з файлу вимкнув адміністратор. Напишіть у підтримку.
        </p>
      )}
      {feed?.paused && (
        <p role="alert" className="rounded-lg border border-warning bg-warning/15 px-3 py-2 text-sm text-foreground">
          Оновлення призупинено після кількох помилок поспіль. Виправте причину й натисніть «Оновити зараз».
        </p>
      )}
      {error && (
        <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {error}
        </p>
      )}
      <p role="status" className="text-sm font-medium text-foreground">{message}</p>

      {data && <FeedForm key={feed?.confirmed_at ?? 'new'} feed={feed} busy={busy} onSave={save} />}
      {feed && (
        <>
          <div className="flex flex-wrap gap-3">
            <Button type="button" variant="outline" onClick={update}
              disabled={busy || feed.switched_off || feed.running || awaited !== undefined}>
              Оновити зараз
            </Button>
            <Button type="button" variant="outline" onClick={() => setRemoving(true)}
              disabled={busy || feed.switched_off}>
              Прибрати файл
            </Button>
          </div>
          <h3 className="text-base font-medium text-foreground">Останні оновлення</h3>
          <Runs runs={data?.runs ?? []} />
        </>
      )}
      <ConfirmDialog open={removing} title="Прибрати файл?" confirmLabel="Прибрати" busy={busy}
        message="Оголошення залишаться, але файл їх більше не змінюватиме, навіть якщо додати його знову."
        onConfirm={remove} onCancel={() => setRemoving(false)} />
    </section>
  );
}
