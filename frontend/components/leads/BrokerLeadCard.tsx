'use client';
import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import { ApiError } from '@/api/client';
import { brokerLeadsApi } from '@/api/leads';
import { leadStatusLabel } from '@/lib/labels';
import { formatDateTime, formatDuration, formatUah, formatUsd } from '@/lib/format';
import type { AppliedRates, BrokerLeadDetail, LeadPartnerStatus, LeadQuestionKey, LeadStatus, SharedBreakdown } from '@/lib/types';
import ConfirmDialog from '@/components/ui/ConfirmDialog';
import Spinner from '@/components/ui/Spinner';
import BreakdownTable from '@/components/calculator/BreakdownTable';
import RepairEstimate from '@/components/calculator/RepairEstimate';
import AccessDenied from './AccessDenied';
import DealActual from './DealActual';
import LeadAssignment from './LeadAssignment';
import LeadNotes from './LeadNotes';
import LeadReminder from './LeadReminder';
import LeadStatusBadge from './LeadStatusBadge';

const TG_HANDLE = /^@?[A-Za-z0-9_]{3,32}$/;

const PARTNER_STATUSES: { value: LeadPartnerStatus; label: string }[] = [
  { value: '', label: '—' },
  { value: 'no_answer', label: 'Не додзвонились' },
  { value: 'thinking', label: 'Думає' },
  { value: 'deposit', label: 'Депозит' },
  { value: 'bought', label: 'Куплено' },
  { value: 'rejected', label: 'Відмова' },
];

/** Statuses that close the lead for good: the cabinet cannot reopen it, so they are confirmed first. */
const CONFIRMED_STATUSES: Partial<Record<LeadStatus, string>> = { rejected: 'Так, відмова', spam: 'Так, спам' };

const QUESTIONS: { key: LeadQuestionKey; label: string }[] = [
  { key: 'q_budget_ok', label: 'Бюджет не нижче порога' },
  { key: 'q_term_ok', label: 'Термін не більше 3 місяців' },
  { key: 'q_knows_repair', label: 'Знає про ремонт' },
  { key: 'q_ready_deposit', label: 'Готовий до депозиту' },
];
const QUALIFICATION_COLORS: Record<string, string> = {
  hot: 'bg-destructive/10 text-destructive',
  cold: 'bg-link/10 text-link',
  unrated: 'bg-muted text-foreground',
};

function interval(fromIso: string, toIso: string): string {
  return formatDuration(Math.max(0, Math.round((new Date(toIso).getTime() - new Date(fromIso).getTime()) / 60000)));
}

function errorText(e: unknown): string {
  if (e instanceof ApiError) {
    const data = (e.data ?? {}) as Record<string, unknown>;
    if (typeof data.detail === 'string' && data.detail) return data.detail;
    // A field error (reminder time, assignee): the first message of the server.
    const field = Object.values(data).find(Array.isArray);
    if (e.status === 400 && typeof field?.[0] === 'string') return field[0];
  }
  return 'Не вдалося виконати дію. Спробуйте ще раз.';
}

function ContactLinks({ lead }: { lead: BrokerLeadDetail }) {
  const digits = lead.phone.replace(/\D/g, '');
  return (
    <div className="space-y-1 text-sm">
      <p>
        Телефон: <a href={`tel:${lead.phone}`} className="text-link hover:underline font-medium">{lead.phone}</a>
      </p>
      {lead.email && <p>Email: <span className="break-all">{lead.email}</span></p>}
      <p>Спосіб зв’язку: <strong>{lead.contact_method_display || '—'}</strong></p>
      {lead.contact_method === 'telegram' && lead.contact_handle && (
        TG_HANDLE.test(lead.contact_handle)
          ? <p>Telegram: <a href={`https://t.me/${lead.contact_handle.replace(/^@/, '')}`} target="_blank" rel="noopener noreferrer"
              className="text-link hover:underline">{lead.contact_handle}</a></p>
          : <p>Telegram: <span className="break-all">{lead.contact_handle}</span></p>
      )}
      {lead.contact_method === 'viber' && (
        <p>Viber: <a href={`viber://chat?number=%2B${digits}`} className="text-link hover:underline">{lead.phone}</a></p>
      )}
      {lead.contact_method !== 'telegram' && lead.contact_handle && (
        <p>Контакт: <span className="break-all">{lead.contact_handle}</span></p>
      )}
    </div>
  );
}

function FirstResponse({ lead }: { lead: BrokerLeadDetail }) {
  if (lead.first_response_at) {
    return <>{formatDateTime(lead.first_response_at)} (через {interval(lead.created_at, lead.first_response_at)})</>;
  }
  return <>{lead.status === 'spam' ? 'не враховується' : 'ще немає'}</>;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="bg-card border border-border rounded-xl p-5">
      <h2 className="font-medium text-foreground mb-3">{title}</h2>
      {children}
    </section>
  );
}

function Snapshot({ lead }: { lead: BrokerLeadDetail }) {
  const snap = lead.calculation_snapshot ?? {};
  const breakdown = snap.breakdown ?? {};
  const hasLines = Object.keys(breakdown).length > 0;
  if (!snap.total_usd && !hasLines) return <p className="text-sm text-muted-foreground">Розрахунку немає</p>;
  return (
    <div className="text-sm">
      {snap.created_at && <p className="text-muted-foreground mb-2">Курси на {formatDateTime(snap.created_at)}</p>}
      {/* The table the client saw: on the phone both read the same lines in the same order. */}
      {hasLines && (
        <BreakdownTable breakdown={breakdown as unknown as SharedBreakdown}
          rates={(snap.rates_snapshot ?? {}) as unknown as AppliedRates} />
      )}
      {!hasLines && snap.total_usd && (
        <p className="mt-2 font-medium">Разом: {formatUsd(snap.total_usd_full ?? snap.total_usd)}
          {snap.total_uah ? ` (≈ ${formatUah(snap.total_uah)})` : ''}
          {snap.is_estimate ? ' — орієнтовно' : ''}</p>
      )}
      <RepairEstimate repair={breakdown.repair} ownLabel="Оцінка клієнта" />
    </div>
  );
}

export default function BrokerLeadCard({ id }: { id: number }) {
  const [lead, setLead] = useState<BrokerLeadDetail | null>(null);
  const [fetching, setFetching] = useState(true);
  const [forbidden, setForbidden] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');
  const [confirming, setConfirming] = useState<LeadStatus | null>(null);

  const load = useCallback(() => {
    setFetching(true);
    brokerLeadsApi.detail(id)
      .then((d) => { setLead(d); setLoadError(''); })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 403) setForbidden(true);
        else if (e instanceof ApiError && e.status === 404) setLoadError('Заявку не знайдено.');
        else setLoadError('Не вдалося завантажити заявку. Спробуйте оновити сторінку.');
      })
      .finally(() => setFetching(false));
  }, [id]);

  useEffect(() => { load(); }, [load]);

  // Without an optimistic update: the screen changes only from the server response.
  const act = async (fn: () => Promise<BrokerLeadDetail>, clearNote = false): Promise<boolean> => {
    setBusy(true);
    setActionError('');
    try {
      setLead(await fn());
      if (clearNote) setNote('');
      return true;
    } catch (e) {
      setActionError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const changeStatus = (status: LeadStatus) =>
    act(() => brokerLeadsApi.setStatus(id, status, lead?.anonymized_at ? '' : note), true);

  if (forbidden) return <AccessDenied />;
  if (fetching && !lead) return <div className="flex justify-center py-20"><Spinner size="lg" /></div>;
  if (!lead) {
    return (
      <div>
        <Link href="/broker/leads" className="text-link hover:underline text-sm">← Заявки</Link>
        <p role="alert" className="mt-4 text-destructive bg-destructive/10 border border-destructive/40 rounded-xl p-4">{loadError}</p>
      </div>
    );
  }

  const closed = ['delivered', 'rejected', 'spam'].includes(lead.status);
  const canTake = !lead.assigned_to && !closed;
  const transitions = lead.allowed_transitions.filter((s) => !(canTake && lead.status === 'new' && s === 'in_progress'));
  const utmEntries = Object.entries(lead.utm ?? {});

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Link href="/broker/leads" className="text-link hover:underline text-sm">← Заявки</Link>
        <h1 className="text-xl font-medium text-foreground font-mono">{lead.public_id}</h1>
        <LeadStatusBadge status={lead.status} label={lead.status_display} />
        {lead.duplicate_of && (
          <span data-testid="lead-duplicate-badge"
            className="rounded bg-warning/15 px-2 py-0.5 text-xs font-medium text-foreground">
            Повтор заявки {lead.duplicate_of}
          </span>
        )}
      </div>

      {/* Sticky: the action may have been far down the card. */}
      {actionError && (
        <div className="sticky top-2 z-10 rounded-lg bg-card">
          <p role="alert" className="text-destructive bg-destructive/10 border border-destructive/40 rounded-lg p-3 text-sm">{actionError}</p>
        </div>
      )}

      <Section title="Клієнт">
        <p className="font-medium text-foreground mb-2 break-words">{lead.name}</p>
        <ContactLinks lead={lead} />
        {lead.comment && <p className="mt-3 text-sm text-foreground whitespace-pre-wrap break-words">Коментар: {lead.comment}</p>}
        <dl className="mt-3 text-sm text-muted-foreground space-y-1">
          {lead.city && <div>Місто: {lead.city}</div>}
          {lead.budget_usd && <div>Бюджет: {formatUsd(lead.budget_usd)}</div>}
          {lead.needed_when_display && <div>Коли потрібне авто: {lead.needed_when_display}</div>}
          <div>Партнер: {lead.partner_name}</div>
        </dl>
      </Section>

      <Section title="Авто та розрахунок">
        {lead.car && <p className="text-sm font-medium mb-2 break-words">{lead.car}</p>}
        {lead.listing && <p className="text-sm mb-2"><Link href={lead.listing.url} className="text-link hover:underline">Відкрити лот #{lead.listing.id}</Link></p>}
        <Snapshot lead={lead} />
      </Section>

      {lead.deal_actual && (
        <Section title="Фактичні витрати">
          <DealActual lead={lead} deal={lead.deal_actual} busy={busy} act={act} />
        </Section>
      )}

      <Section title="Джерело заявки">
        <dl data-testid="lead-source-block" className="text-sm space-y-1">
          <div>Точка входу: {lead.source_display}</div>
          {utmEntries.length === 0 ? <div>UTM: пряме</div> : utmEntries.map(([k, v]) => (
            <div key={k}>UTM {k}: <span data-testid={`utm-${k}`} className="break-all">{v}</span></div>
          ))}
          <div>Реферер: <span className="break-all">{lead.referrer || '—'}</span></div>
          <div>Сторінка входу: <span className="break-all">{lead.entry_page_url || '—'}</span></div>
          <div>Сторінка заявки: <span className="break-all">{lead.page_url || '—'}</span></div>
          <div data-testid="first-response">Перша реакція: <FirstResponse lead={lead} /></div>
        </dl>
      </Section>

      <Section title="Робота із заявкою">
        <p className="text-sm text-muted-foreground mb-3">
          Відповідальний: {lead.assigned_to ? lead.assigned_to.name : 'не призначено'}
        </p>
        {canTake && (
          <button type="button" disabled={busy} onClick={() => act(() => brokerLeadsApi.take(lead.id))}
            className="mb-3 min-h-11 bg-primary hover:bg-primary/90 disabled:opacity-60 text-primary-foreground px-4 py-2 rounded-lg font-medium">
            Взяти в роботу
          </button>
        )}
        {!closed && <LeadAssignment lead={lead} busy={busy} act={act} />}
        {transitions.length > 0 ? (
          <>
            {!lead.anonymized_at && (
              <label className="block text-sm text-foreground mb-3">
                <span className="block mb-1">Нотатка до зміни статусу</span>
                <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} rows={2}
                  className="border border-input rounded-lg px-3 py-2 w-full" />
              </label>
            )}
            <div className="flex flex-wrap gap-2">
              {transitions.map((s: LeadStatus) => (
                <button key={s} type="button" disabled={busy} onClick={() => (CONFIRMED_STATUSES[s] ? setConfirming(s) : changeStatus(s))}
                  className="border border-link text-link hover:bg-link/10 disabled:opacity-60 px-3 py-1.5 rounded-lg text-sm font-medium">
                  {leadStatusLabel(s)}
                </button>
              ))}
            </div>
          </>
        ) : (
          <p className="text-sm text-muted-foreground">Заявку закрито, переходів немає.</p>
        )}
        <label className="block text-sm text-foreground mt-4">
          <span className="block mb-1">Статус за словами партнера</span>
          <select value={lead.partner_status} disabled={busy}
            onChange={(e) => act(() => brokerLeadsApi.setPartnerStatus(lead.id, e.target.value as LeadPartnerStatus))}
            className="border border-input rounded-lg px-3 py-1.5">
            {PARTNER_STATUSES.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
          </select>
        </label>
      </Section>

      <ConfirmDialog open={confirming !== null} busy={busy}
        title={`Позначити заявку як «${confirming ? leadStatusLabel(confirming) : ''}»?`}
        message="Заявку буде закрито, повернути її в роботу з кабінету не вийде."
        confirmLabel={confirming ? CONFIRMED_STATUSES[confirming] : undefined}
        onCancel={() => setConfirming(null)}
        onConfirm={() => {
          if (!confirming) return;
          setConfirming(null);
          return changeStatus(confirming);
        }} />

      {lead.anonymized_at ? (
        <Section title="Нотатки й нагадування">
          <p data-testid="lead-erased" className="text-sm text-muted-foreground">
            Дані клієнта стерто {formatDateTime(lead.anonymized_at)}: нотатки й нагадування більше не додаються.
          </p>
        </Section>
      ) : (
        <>
          <Section title="Нагадування зателефонувати">
            <LeadReminder lead={lead} busy={busy} act={act} />
          </Section>

          <Section title="Нотатки">
            <LeadNotes lead={lead} busy={busy} act={act} />
          </Section>
        </>
      )}

      <Section title="Кваліфікація">
        <p className="mb-3">
          <span data-testid="lead-qualification"
            className={`inline-block text-xs px-2 py-1 rounded font-medium ${QUALIFICATION_COLORS[lead.qualification] ?? QUALIFICATION_COLORS.unrated}`}>
            {lead.qualification_display}
          </span>
        </p>
        <div className="space-y-2 text-sm">
          {QUESTIONS.map((q) => (
            <fieldset key={q.key} className="flex flex-wrap items-center gap-3" disabled={busy}>
              <legend className="sr-only">{q.label}</legend>
              <span className="w-64 text-foreground" aria-hidden="true">{q.label}</span>
              {([['Так', true], ['Ні', false]] as const).map(([text, value]) => (
                <label key={text} className="flex items-center gap-1">
                  <input type="radio" name={q.key} checked={lead[q.key] === value}
                    onChange={() => act(() => brokerLeadsApi.setQualification(lead.id, { [q.key]: value }))} />
                  <span>{text}<span className="sr-only"> — {q.label}</span></span>
                </label>
              ))}
            </fieldset>
          ))}
        </div>
        {lead.attribution_until && (
          <p className="mt-3 text-xs text-muted-foreground">Атрибуція партнера діє до {formatDateTime(lead.attribution_until)}</p>
        )}
      </Section>

      <Section title="Журнал статусів">
        <ol data-testid="lead-history" className="space-y-2 text-sm">
          {lead.history.map((h) => (
            <li key={h.id} data-testid="history-item" className="border-l-2 border-border pl-3">
              <p className="text-foreground">
                {h.from_status_display ? `${h.from_status_display} → ` : ''}<strong>{h.to_status_display}</strong>
              </p>
              <p className="text-xs text-muted-foreground">{formatDateTime(h.created_at)} · {h.changed_by ? h.changed_by.name : 'клієнт / система'}</p>
              {h.note && <p className="text-foreground break-words">{h.note}</p>}
            </li>
          ))}
        </ol>
      </Section>
    </div>
  );
}
