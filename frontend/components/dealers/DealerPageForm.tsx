'use client';
import MediaImage from '@/components/ui/MediaImage';
import Link from 'next/link';
import { useEffect, useState, type FormEvent } from 'react';
import { dealerPageApi } from '@/api/dealers';
import { localApi } from '@/api/local';
import CityAutocomplete from '@/components/local/CityAutocomplete';
import { FIELD_CLASS, FIELD_LABEL_CLASS } from '@/components/local/field-classes';
import { Button } from '@/components/shadcn/button';
import { getErrorMessage } from '@/lib/errors';
import type { DealerPageStatus, LocalConfig, MyDealerPage } from '@/lib/types';

const STATUS_TEXT: Record<DealerPageStatus, string> = {
  draft: 'Чернетка: сторінку ще не видно відвідувачам.',
  moderation: 'Сторінка на модерації, відвідувачі її поки не бачать.',
  published: 'Сторінку опубліковано. Зміни тексту чи логотипа повертають її на модерацію.',
  rejected: 'Модератор відхилив сторінку. Виправте й надішліть ще раз.',
  blocked: 'Сторінку заблоковано модератором.',
};

export default function DealerPageForm({ initial }: { initial: MyDealerPage }) {
  const [page, setPage] = useState(initial);
  const [form, setForm] = useState(initial);
  const [config, setConfig] = useState<LocalConfig | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    // Without the limits the city search works with its own defaults.
    void localApi.config().then(setConfig).catch(() => {});
  }, []);

  const set = <K extends keyof MyDealerPage>(key: K, value: MyDealerPage[K]) => {
    setForm(f => ({ ...f, [key]: value }));
    setSaved(false);
  };

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError('');
    setSaved(false);
    try {
      await action();
    } catch (e) {
      setError(getErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const saveFields = () => {
    const { name, description, city, address, working_hours } = form;
    return dealerPageApi.save({ name, description, city, address, working_hours });
  };

  const apply = (next: MyDealerPage) => {
    setPage(next);
    setForm(next);
  };

  const save = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      apply(await saveFields());
      setSaved(true);
    });
  };

  // What is typed is saved first, so the moderator gets what the dealer sees.
  const submit = () => run(async () => {
    apply(await saveFields());
    apply(await dealerPageApi.submit());
  });

  // A logo change does not touch the typed fields.
  const applyLogo = (next: MyDealerPage) => {
    setPage(next);
    setForm(f => ({ ...f, logo: next.logo }));
  };

  if (page.status === 'blocked') {
    return (
      <div className="rounded-xl border border-border bg-card p-4 text-sm">
        <p className="font-medium text-foreground">{STATUS_TEXT.blocked}</p>
        {page.moderation_comment && <p className="text-destructive">Причина: {page.moderation_comment}</p>}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-border bg-card p-4 text-sm">
        <p data-testid="dealer-page-status" className="font-medium text-foreground">{STATUS_TEXT[page.status]}</p>
        {page.moderation_comment && <p className="text-destructive">Причина: {page.moderation_comment}</p>}
        {page.public_slug && (
          <Link href={`/dealers/${page.public_slug}`} className="mt-2 inline-block text-link underline">
            Переглянути сторінку
          </Link>
        )}
      </div>

      {!page.has_phone && (
        <div className="rounded-xl border border-border bg-card p-4 text-sm">
          <p>
            Щоб на сторінці був телефон, <Link href="/me/telegram" className="text-link underline">підтвердіть номер через Telegram</Link>.
          </p>
        </div>
      )}

      <form method="post" onSubmit={save} className="space-y-3 rounded-xl border border-border bg-card p-4">
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Назва салону</span>
          <input value={form.name} maxLength={100} className={FIELD_CLASS} onChange={e => set('name', e.target.value)} />
        </label>
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Опис</span>
          <textarea value={form.description} maxLength={3000} rows={6} className={FIELD_CLASS}
            onChange={e => set('description', e.target.value)} />
        </label>
        <CityAutocomplete id="dealer-city" label="Місто" value={form.city_option}
          minChars={config?.city_search_min_chars ?? 2} limit={config?.city_search_limit ?? 20}
          onChange={option => {
            setForm(f => ({ ...f, city: option?.id ?? null, city_option: option }));
            setSaved(false);
          }} />
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Адреса</span>
          <input value={form.address} maxLength={200} className={FIELD_CLASS} onChange={e => set('address', e.target.value)} />
        </label>
        <label className="block">
          <span className={FIELD_LABEL_CLASS}>Графік роботи</span>
          <input value={form.working_hours} maxLength={200} placeholder="Пн–Пт 9:00–18:00" className={FIELD_CLASS}
            onChange={e => set('working_hours', e.target.value)} />
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" variant="outline" disabled={busy}>Зберегти</Button>
          {(page.status === 'draft' || page.status === 'rejected') && (
            <Button type="button" disabled={busy || !form.name || !form.city} onClick={() => void submit()}>
              Опублікувати
            </Button>
          )}
          {(page.status === 'published' || page.status === 'moderation') && (
            <Button type="button" variant="ghost" disabled={busy}
              onClick={() => void run(async () => apply(await dealerPageApi.withdraw()))}>
              Зняти з публікації
            </Button>
          )}
          <span role="status" className="text-sm text-muted-foreground">{saved ? 'Збережено' : ''}</span>
        </div>
        {(page.status === 'draft' || page.status === 'rejected') && (
          <p className="text-xs text-muted-foreground">Перед публікацією сторінку перевірить модератор.</p>
        )}
      </form>

      <fieldset className="space-y-2 rounded-xl border border-border bg-card p-4">
        <legend className={FIELD_LABEL_CLASS}>Логотип</legend>
        {form.logo && (
          <div className="relative size-24 overflow-hidden rounded-lg border border-border bg-background">
            <MediaImage src={form.logo} alt="Ваш логотип" fill sizes="96px" className="object-contain" />
          </div>
        )}
        <input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} aria-label="Файл логотипа"
          className="max-w-full text-sm"
          onChange={e => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file) void run(async () => applyLogo(await dealerPageApi.setLogo(file)));
          }} />
        {form.logo && (
          <Button type="button" variant="ghost" size="sm" disabled={busy}
            onClick={() => void run(async () => applyLogo(await dealerPageApi.removeLogo()))}>
            Видалити логотип
          </Button>
        )}
      </fieldset>

      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
