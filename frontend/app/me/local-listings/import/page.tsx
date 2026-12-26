'use client';
import { useState } from 'react';
import Link from 'next/link';
import { localApi, type ImportResult } from '@/api/local';
import DealerFeed from '@/components/local/DealerFeed';
import ImportRows from '@/components/local/ImportRows';
import LinkImport, { type ImportedAd } from '@/components/local/LinkImport';
import LocalListingForm from '@/components/local/LocalListingForm';
import PhoneVerifyTelegram from '@/components/PhoneVerifyTelegram';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import EmailNotVerified from '@/components/ui/EmailNotVerified';
import DealersOnly from '@/components/dealers/DealersOnly';
import CabinetBackLink from '@/components/ui/CabinetBackLink';
import LoadingState from '@/components/ui/LoadingState';
import { useAuth } from '@/lib/auth-context';
import { ApiError, firstDataMessage, getErrorMessage } from '@/lib/errors';
import { focusOnMount } from '@/lib/focus';
import { useSiteConfig } from '@/lib/use-site-config';
import { useRequireAuth } from '@/lib/use-require-auth';

type Confirmations = { rules: boolean; legal: boolean };
const NOTHING_CONFIRMED: Confirmations = { rules: false, legal: false };

/** A refusal of the server names its reason better than «no access». */
function failureText(err: unknown): string {
  if (err instanceof ApiError && err.status === 403) return firstDataMessage(err.data) ?? getErrorMessage(err);
  return getErrorMessage(err);
}

const errorCode = (err: unknown) =>
  err instanceof ApiError && err.status === 403 ? (err.data as { code?: string } | null)?.code : undefined;

function ImportForm() {
  const [file, setFile] = useState<File | null>(null);
  const [checked, setChecked] = useState<ImportResult | null>(null);
  const [created, setCreated] = useState<ImportResult | null>(null);
  const [confirmed, setConfirmed] = useState(NOTHING_CONFIRMED);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const { refreshUser } = useAuth();

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  async function downloadTemplate() {
    await run(async () => {
      const url = URL.createObjectURL(await localApi.importTemplate());
      const link = document.createElement('a');
      link.href = url;
      link.download = 'autoforyou-listings.csv';
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }

  function chooseFile(chosen: File | null) {
    setFile(chosen);
    setChecked(null);
    setCreated(null);
    setError(null);
  }

  if (errorCode(error) === 'phone_not_verified') {
    return <PhoneVerifyTelegram onCheck={async () => { await refreshUser(); setError(null); }} />;
  }

  const result = created ?? checked;
  return (
    <div className="space-y-4">
      <h2 className="text-lg font-medium text-foreground">Багато авто з файлу CSV</h2>
      <div className="space-y-2 text-sm text-foreground">
        <p>Один рядок файлу — одне авто. Перший рядок — назви колонок, їх не змінюйте.</p>
        <p>
          Обов&apos;язкові колонки: марка, модель, рік, пробіг, паливо, коробка, кузов, привід, колір, чи
          розмитнене, чи було в ДТП, ціна, валюта, область і місто. Значення пишіть так, як у прикладі.
        </p>
        <p>
          Колонка <code>external_id</code> — ваш номер авто: з нею повторне завантаження файлу не створить дублів.
          Фото додаються вже в чернетках, після чого кожну чернетку треба надіслати на модерацію.
        </p>
      </div>
      <Button type="button" variant="outline" onClick={downloadTemplate} disabled={busy}>Завантажити шаблон CSV</Button>

      <form
        className="space-y-3"
        onSubmit={event => {
          event.preventDefault();
          if (file) run(async () => { setCreated(null); setChecked(await localApi.importCheck(file)); });
        }}
      >
        <label htmlFor="import-file" className="block text-sm font-medium text-foreground">Файл CSV</label>
        <Input id="import-file" type="file" accept=".csv,text/csv" className="h-auto py-2"
          onChange={event => chooseFile(event.target.files?.[0] ?? null)} />
        <Button type="submit" disabled={!file || busy}>Перевірити</Button>
      </form>

      {error !== null && (errorCode(error) === 'email_not_verified' ? <EmailNotVerified /> : (
        <p role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {failureText(error)}
        </p>
      ))}

      {result && (
        <section aria-label="Результат" className="space-y-3">
          <p role="status" className="text-sm font-medium text-foreground">
            {created
              ? `Створено чернеток: ${created.ok}. Пропущено рядків: ${created.total - created.ok}.`
              : `Готові до створення: ${result.ok} з ${result.total}.`}
          </p>
          {result.unknown_columns.length > 0 && (
            <p className="rounded-lg border border-warning bg-warning/15 px-3 py-2 text-sm text-foreground">
              Ці колонки не використовуються: {result.unknown_columns.join(', ')}.
            </p>
          )}
          {created && created.ok > 0 && (
            <Button asChild>
              <Link href="/me/local-listings?tab=draft">Відкрити чернетки</Link>
            </Button>
          )}
          {!created && result.ok > 0 && file && (
            <form
              className="space-y-3"
              onSubmit={event => {
                event.preventDefault();
                run(async () => { setCreated(await localApi.importCreate(file)); });
              }}
            >
              <label className="flex cursor-pointer items-start gap-3 text-sm text-foreground">
                <input type="checkbox" required className="mt-0.5 h-4 w-4 rounded border-input"
                  checked={confirmed.rules}
                  onChange={event => setConfirmed({ ...confirmed, rules: event.target.checked })} />
                <span>
                  Погоджуюсь з <a href="/rules" target="_blank" className="text-link underline">правилами розміщення
                  оголошень</a> та <a href="/terms" target="_blank" className="text-link underline">умовами
                  використання</a>
                </span>
              </label>
              <label className="flex cursor-pointer items-start gap-3 text-sm text-foreground">
                <input type="checkbox" required className="mt-0.5 h-4 w-4 rounded border-input"
                  checked={confirmed.legal}
                  onChange={event => setConfirmed({ ...confirmed, legal: event.target.checked })} />
                <span>
                  Усі авто з файлу не в розшуку, не в заставі, документи в наявності
                  (<a href="/rules#forbidden" target="_blank" className="text-link underline">що забороняється</a>)
                </span>
              </label>
              <Button type="submit" disabled={busy}>Створити чернетки ({result.ok})</Button>
            </form>
          )}
          <ImportRows rows={result.rows} />
        </section>
      )}
    </div>
  );
}

/** The ordinary form with the answers that were read, and what is left to the seller. */
function ImportedAdForm({ ad, onBack }: { ad: ImportedAd; onBack: () => void }) {
  return (
    <>
      <section aria-labelledby="imported-title" className="mb-6 space-y-2 rounded-xl border border-border bg-muted p-4 text-sm text-foreground">
        <h2 id="imported-title" ref={focusOnMount} tabIndex={-1} className="text-lg font-medium focus:outline-none">
          Перевірте оголошення
        </h2>
        {ad.missing.length > 0 && (
          <p>Не знайшли: <strong className="font-medium">{ad.missing.join(', ')}</strong>. Заповніть ці поля самі.</p>
        )}
        {ad.contacts_removed && <p>Телефон і посилання з опису прибрали: покупці побачать номер із вашого профілю.</p>}
        {ad.lostPhotos > 0 && <p>Не завантажилися фото: {ad.lostPhotos}. Додайте їх нижче.</p>}
        <Button type="button" variant="outline" onClick={onBack}>Інше посилання</Button>
      </section>
      <LocalListingForm initial={ad.answers} importedPhotos={ad.files} />
    </>
  );
}

export default function ImportListingsPage() {
  const { user, loading } = useRequireAuth();
  const linkImport = useSiteConfig()?.link_import_enabled === true;
  const [ad, setAd] = useState<ImportedAd | null>(null);
  if (loading || !user) return <LoadingState />;

  return (
    <div className="mx-auto max-w-2xl">
      <CabinetBackLink href="/me/local-listings" label="Мої оголошення" />
      <h1 className="mb-4 text-2xl font-medium text-foreground">Перенести оголошення</h1>
      {!user.is_verified_dealer ? <DealersOnly title="Завантаження доступне перевіреним дилерам" />
        : ad ? <ImportedAdForm ad={ad} onBack={() => setAd(null)} />
        : <>{linkImport && <LinkImport onRead={setAd} />}<ImportForm /><DealerFeed /></>}
    </div>
  );
}
