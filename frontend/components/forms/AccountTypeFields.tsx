'use client';
import { useId } from 'react';
import Link from 'next/link';
import { useSiteConfig } from '@/lib/use-site-config';
import type { AccountType, ImportRegion } from '@/lib/types';

/** Self-declared profile data: it opens no access, rights are checked by the backend separately. */
export interface AccountProfile {
  account_types: AccountType[];
  import_regions: ImportRegion[];
}

export type AccountProfileErrors = Partial<Record<keyof AccountProfile, string>>;

export const DEFAULT_ACCOUNT_PROFILE: AccountProfile = { account_types: ['private'], import_regions: [] };

const TYPES: { value: AccountType; title: string; hint: string }[] = [
  { value: 'private', title: 'Купити або продати авто', hint: 'Як приватна особа, для себе.' },
  { value: 'master', title: 'Надаю послуги (майстер)', hint: 'Ремонт та обслуговування авто.' },
  { value: 'dealer', title: 'Продаю авто як бізнес', hint: 'Перекуп або дилер.' },
  { value: 'importer', title: 'Приганяю авто з-за кордону', hint: 'Під замовлення або на продаж.' },
];

const REGIONS: { value: ImportRegion; title: string }[] = [
  { value: 'usa', title: 'США' },
  { value: 'europe', title: 'Європа' },
  { value: 'asia', title: 'Азія' },
];

/** A switched-off module hides its card and its next step. */
function useModules() {
  const config = useSiteConfig();
  return { services: config?.services_enabled === true, dealers: config?.dealers_enabled === true };
}

export function accountProfileErrors({ account_types, import_regions }: AccountProfile): AccountProfileErrors {
  if (!account_types.length) return { account_types: 'Оберіть хоча б один варіант.' };
  if (account_types.includes('importer') && !import_regions.length) {
    return { import_regions: 'Оберіть хоча б один регіон.' };
  }
  return {};
}

/** Regions stay in the form state while the importer card is off, but are not sent. */
export function accountProfilePayload({ account_types, import_regions }: AccountProfile): AccountProfile {
  return { account_types, import_regions: account_types.includes('importer') ? import_regions : [] };
}

const toggle = <T,>(list: T[], item: T, on: boolean) => (on ? [...list, item] : list.filter((x) => x !== item));

const checkbox = 'mt-0.5 h-4 w-4 shrink-0 rounded border-input accent-primary cursor-pointer';
const card = 'flex cursor-pointer items-start gap-3 rounded-lg border border-input p-3 has-[:checked]:border-primary has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring';

export function AccountTypeFields({ value, onChange, errors, inProfile = false }: {
  value: AccountProfile;
  onChange: (value: AccountProfile) => void;
  errors: AccountProfileErrors;
  inProfile?: boolean;
}) {
  const id = useId();
  const { services } = useModules();
  return (
    <div className="space-y-3">
      <fieldset aria-describedby={`${id}-note${errors.account_types ? ` ${id}-types-err` : ''}`}>
        <legend className="text-sm font-medium text-foreground mb-1">Що ви хочете робити?</legend>
        <p id={`${id}-note`} className="text-sm text-muted-foreground mb-2">
          {inProfile
            ? 'Можна обрати кілька. Інші користувачі цього не бачать.'
            : 'Оберіть одне. Купувати й продавати авто можна з будь-яким варіантом. Інші користувачі цього не бачать, змінити або додати ще можна в профілі.'}
        </p>
        <div className="grid gap-2 sm:grid-cols-2">
          {TYPES.filter((t) => t.value !== 'master' || services).map((t) => (
            <label key={t.value} className={card}>
              {/* One type at registration; more can be added in the profile. */}
              <input type={inProfile ? 'checkbox' : 'radio'} name={`${id}-type`} className={checkbox} value={t.value}
                checked={value.account_types.includes(t.value)}
                onChange={(e) => onChange({
                  ...value,
                  account_types: inProfile ? toggle(value.account_types, t.value, e.target.checked) : [t.value],
                })}
                aria-invalid={errors.account_types ? true : undefined}
                aria-labelledby={`${id}-${t.value}`} aria-describedby={`${id}-${t.value}-hint`} />
              <span>
                <span id={`${id}-${t.value}`} className="block text-sm font-medium text-foreground">{t.title}</span>
                <span id={`${id}-${t.value}-hint`} className="block text-sm text-muted-foreground">{t.hint}</span>
              </span>
            </label>
          ))}
        </div>
        {errors.account_types && (
          <p id={`${id}-types-err`} data-testid="account_types-error" className="mt-1 text-sm text-destructive">
            {errors.account_types}
          </p>
        )}
      </fieldset>

      {value.account_types.includes('importer') && (
        <fieldset aria-describedby={`${id}-calc${errors.import_regions ? ` ${id}-regions-err` : ''}`}>
          <legend className="text-sm font-medium text-foreground mb-2">Звідки приганяєте?</legend>
          <div className="flex flex-wrap gap-2">
            {REGIONS.map((r) => (
              <label key={r.value} className={card}>
                <input type="checkbox" className={checkbox} value={r.value}
                  checked={value.import_regions.includes(r.value)}
                  onChange={(e) => onChange({ ...value, import_regions: toggle(value.import_regions, r.value, e.target.checked) })}
                  aria-invalid={errors.import_regions ? true : undefined} />
                <span className="text-sm text-foreground">{r.title}</span>
              </label>
            ))}
          </div>
          <p id={`${id}-calc`} className="mt-1 text-sm text-muted-foreground">
            Калькулятор на сайті рахує лише авто зі США.
          </p>
          {errors.import_regions && (
            <p id={`${id}-regions-err`} data-testid="import_regions-error" className="mt-1 text-sm text-destructive">
              {errors.import_regions}
            </p>
          )}
        </fieldset>
      )}
    </div>
  );
}

/** What each chosen type can fill in next; every step is optional. A switched-off module has no step (its page is 404). */
export function AccountTypeNextSteps({ types, isVerifiedDealer = false, hrefFor = (path) => path }: {
  types: AccountType[];
  isVerifiedDealer?: boolean;
  /** A guest right after registration goes through the login page. */
  hrefFor?: (path: string) => string;
}) {
  const modules = useModules();
  const steps = [
    modules.dealers && !isVerifiedDealer && (types.includes('dealer') || types.includes('importer'))
      && { path: '/dealers/apply', title: 'Подати заявку дилера' },
    modules.services && types.includes('master') && { path: '/me/master', title: 'Заповнити сторінку майстра' },
  ].filter((s) => !!s);
  if (!steps.length) return null;
  return (
    <div data-testid="account-next-steps" className="mt-4 text-sm">
      <p className="font-medium text-foreground">Наступні кроки</p>
      <ul className="mt-1 space-y-1">
        {steps.map((s) => (
          <li key={s.path}><Link href={hrefFor(s.path)} className="text-link underline">{s.title}</Link></li>
        ))}
      </ul>
      <p className="mt-1 text-muted-foreground">Можна зробити пізніше: посилання є в профілі.</p>
    </div>
  );
}
