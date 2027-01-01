'use client';
/**
 * The feedback form on /contacts (9.37). A guest or a signed-in user; the same anti-spam as for the lead.
 */
import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { CircleAlert, CircleCheck, Send } from 'lucide-react';
import { ApiError } from '@/api/client';
import { feedbackApi } from '@/api/feedback';
import { useAuth } from '@/lib/auth-context';
import { useAuthConfig, useCaptchaState } from '@/lib/captcha';
import { focusFirstInvalid, splitFieldErrors } from '@/lib/form-errors';
import { ICON_STROKE } from '@/lib/utils';
import type { ContactMessageTopic } from '@/lib/types';
import Captcha from '@/components/ui/Captcha';
import FieldError from '@/components/ui/FieldError';
import { Button } from '@/components/shadcn/button';
import { Input } from '@/components/shadcn/input';
import { Label } from '@/components/shadcn/label';
import { Textarea } from '@/components/shadcn/textarea';
import { FIELD_CLASS } from '@/components/local/field-classes';

const TOPICS: { value: ContactMessageTopic; label: string }[] = [
  { value: 'import', label: 'Пригін авто' },
  { value: 'listing', label: 'Оголошення на сайті' },
  { value: 'site', label: 'Робота сайту' },
  { value: 'personal_data', label: 'Персональні дані' },
  { value: 'other', label: 'Інше' },
];
const FIELDS = ['name', 'reply_to', 'topic', 'text', 'consent'] as const;
const GENERAL_ERROR = 'Не вдалося надіслати повідомлення. Спробуйте ще раз пізніше.';

export default function FeedbackForm() {
  const { user } = useAuth();
  const { config, error: configError, retry: retryConfig } = useAuthConfig();
  const captcha = useCaptchaState();
  const formRef = useRef<HTMLFormElement>(null);
  const touched = useRef({ name: false, replyTo: false });

  const [name, setName] = useState('');
  const [replyTo, setReplyTo] = useState('');
  const [topic, setTopic] = useState<ContactMessageTopic | ''>('');
  const [text, setText] = useState('');
  const [consent, setConsent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [sent, setSent] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [general, setGeneral] = useState('');
  // Grows with each failed submission: focus goes to the first field with an error.
  const [focusTick, setFocusTick] = useState(0);

  // Pre-filling from the profile: only until the person touches the field themselves.
  useEffect(() => {
    if (!user) return;
    if (!touched.current.name) setName([user.first_name, user.last_name].filter(Boolean).join(' '));
    if (!touched.current.replyTo) setReplyTo(user.email ?? '');
  }, [user]);

  useEffect(() => {
    if (focusTick) focusFirstInvalid(formRef.current);
  }, [focusTick]);

  const showErrors = (fields: Record<string, string>) => {
    setErrors(fields);
    setFocusTick((t) => t + 1);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    const local: Record<string, string> = {};
    if (!replyTo.trim()) local.reply_to = 'Вкажіть email або телефон.';
    if (!topic) local.topic = 'Оберіть тему.';
    if (!text.trim()) local.text = 'Напишіть повідомлення.';
    if (!consent) local.consent = 'Потрібна згода на обробку персональних даних.';
    setGeneral('');
    if (!topic || Object.keys(local).length) { showErrors(local); return; }
    setErrors({});
    setSubmitting(true);
    try {
      await feedbackApi.send({
        name: name.trim(), reply_to: replyTo.trim(), topic, text: text.trim(), consent, ...captcha.payload(),
      });
      setSent(true);
      setTopic('');
      setText('');
      setConsent(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        setGeneral('Забагато повідомлень, спробуйте пізніше.');
      } else {
        const parsed = splitFieldErrors(err, FIELDS, GENERAL_ERROR);
        showErrors(parsed.fieldErrors);
        setGeneral(err instanceof ApiError && (err.status === 400 || err.status === 0) ? parsed.general : GENERAL_ERROR);
      }
    } finally {
      setSubmitting(false);
      captcha.bump(); // token is one-time: a new one after each server response
    }
  };

  if (sent) {
    return (
      <div role="status" data-testid="feedback-sent" className="rounded-xl border bg-card p-5 text-card-foreground shadow-sm">
        <p className="flex items-center gap-2 font-medium text-foreground">
          <CircleCheck className="size-5 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
          Повідомлення надіслано
        </p>
        <p className="mt-2 text-sm text-muted-foreground">Відповімо на вказаний email або телефон.</p>
        <Button type="button" variant="outline" className="mt-4" onClick={() => setSent(false)}>
          Написати ще
        </Button>
      </div>
    );
  }

  const described = (field: string) => ({
    'aria-invalid': !!errors[field],
    'aria-describedby': errors[field] ? `feedback-${field}-err` : undefined,
  });

  return (
    <form method="post" ref={formRef} onSubmit={submit} noValidate data-testid="feedback-form"
      className="space-y-5 rounded-xl border bg-card p-5 text-card-foreground shadow-sm sm:p-6">
      <div>
        <Label htmlFor="feedback-name" className="mb-1.5">Ім&apos;я (необов&apos;язково)</Label>
        <Input id="feedback-name" name="name" maxLength={100} autoComplete="name" value={name} {...described('name')}
          onChange={(e) => { touched.current.name = true; setName(e.target.value); }} />
        <FieldError id="feedback-name-err" text={errors.name} />
      </div>

      <div>
        <Label htmlFor="feedback-reply_to" className="mb-1.5">Email або телефон для відповіді *</Label>
        <Input id="feedback-reply_to" name="reply_to" required maxLength={254} value={replyTo} {...described('reply_to')}
          onChange={(e) => { touched.current.replyTo = true; setReplyTo(e.target.value); }} />
        <FieldError id="feedback-reply_to-err" text={errors.reply_to} />
      </div>

      <div>
        <Label htmlFor="feedback-topic" className="mb-1.5">Тема *</Label>
        <select id="feedback-topic" name="topic" required value={topic} className={FIELD_CLASS} {...described('topic')}
          onChange={(e) => setTopic(e.target.value as ContactMessageTopic | '')}>
          <option value="">Оберіть тему</option>
          {TOPICS.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
        </select>
        <FieldError id="feedback-topic-err" text={errors.topic} />
      </div>

      <div>
        <Label htmlFor="feedback-text" className="mb-1.5">Повідомлення *</Label>
        <Textarea id="feedback-text" name="text" required rows={5} maxLength={2000} value={text} {...described('text')}
          onChange={(e) => setText(e.target.value)} />
        <FieldError id="feedback-text-err" text={errors.text} />
      </div>

      <div>
        <label htmlFor="feedback-consent" className="flex items-start gap-2.5 text-sm text-foreground">
          <input id="feedback-consent" name="consent" type="checkbox" className="mt-0.5 size-5 shrink-0 accent-primary"
            checked={consent} {...described('consent')} onChange={(e) => setConsent(e.target.checked)} />
          <span>
            Погоджуюсь на обробку персональних даних відповідно до{' '}
            <Link href="/privacy" target="_blank" className="text-link underline underline-offset-4">політики конфіденційності</Link>
          </span>
        </label>
        <FieldError id="feedback-consent-err" text={errors.consent} />
      </div>

      {/* Honeypot: in honeypot mode the Captcha draws the field, in the others — here. */}
      {config?.captcha.provider !== 'honeypot' && (
        <div aria-hidden="true" style={{ position: 'absolute', left: '-10000px', width: 1, height: 1, overflow: 'hidden' }}>
          <input type="text" name="website" tabIndex={-1} autoComplete="off" defaultValue=""
            onChange={(e) => captcha.setWebsite(e.target.value)} />
        </div>
      )}
      <Captcha config={config?.captcha ?? null} onToken={captcha.setToken}
        resetKey={captcha.resetKey} onHoneypot={captcha.setWebsite} />

      {(general || configError) && (
        <div role="alert" className="flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm text-destructive">
          <CircleAlert className="mt-0.5 size-4 shrink-0" strokeWidth={ICON_STROKE} aria-hidden="true" />
          <span>{general || 'Не вдалося завантажити перевірку безпеки.'}</span>
          {configError && (
            <button type="button" onClick={retryConfig} className="underline underline-offset-4">Спробувати ще раз</button>
          )}
        </div>
      )}

      <Button type="submit" size="lg" disabled={!captcha.ready || submitting} className="w-full text-base font-medium">
        <Send strokeWidth={ICON_STROKE} aria-hidden="true" />
        {submitting ? 'Надсилаю…' : 'Надіслати'}
      </Button>
    </form>
  );
}
