import type { LeadStatus } from './types';

/** Підписи статусів заявки для клієнта (шаг 6, задача 2.3). */
export const LEAD_STATUS_LABELS: Record<LeadStatus, string> = {
  new: 'Нова',
  in_progress: 'У роботі',
  contract: 'Договір',
  car_bought: 'Авто куплено',
  in_transit: 'В дорозі',
  customs: 'Розмитнення',
  delivered: 'Видано',
  rejected: 'Відмова',
  spam: 'Спам',
};

export function leadStatusLabel(status: string, fallback = ''): string {
  return (LEAD_STATUS_LABELS as Record<string, string>)[status] || fallback || status;
}

/** Згоди (задача 1.14): тексти чекбокса 18+ і помилок, щоб не розмазувати по компонентах. */
export const COOKIE_SETTINGS_LABEL = 'Налаштування cookie';
export const AGE_18_LABEL = 'Мені виповнилося 18 років';
export const AGE_18_REQUIRED = 'Підтвердіть, що вам виповнилося 18 років';

/** Сторінки довіри (задача 2.13). */
export const HOW_IT_WORKS_LABEL = 'Як працює пригон';
export const FAQ_LABEL = 'Питання та відповіді';
export const HOW_IT_WORKS_SOON = "Інформація скоро з'явиться";
export const CALC_COST_LABEL = 'Розрахувати вартість';

/** Назви сторінок для хлібних крихт (задача 9.54). */
export const HOME_LABEL = 'Головна';
export const CALCULATOR_LABEL = 'Калькулятор вартості';
export const LANDING_INDEX_LABEL = 'Пригон авто з США';

/** Єдині назви (задача 10.18): розділ каталогу, послуга, головна кнопка шапки. */
export const CATALOG_LABEL = 'Каталог Україна';
export const SERVICE_LABEL = LANDING_INDEX_LABEL;
export const PRIMARY_CTA_LABEL = 'Порахувати';

/** Підписи нижньої мобільної панелі картки (6.6): уточнюються при приймання в одному місці. */
export const MOBILE_BAR_LABELS = {
  call: 'Подзвонити',
  write: 'Написати',
  calculate: 'Розрахувати',
  lead: 'Залишити заявку',
} as const;

/** Довіра до продавця (задача 8.6). */
export const VERIFIED_DEALER_LABEL = 'Перевірений дилер';
export const SELLER_ALL_LISTINGS_LABEL = 'Усі оголошення продавця';
export const SELLER_NOT_FOUND = 'Продавця не знайдено';
export const SAFE_DEAL_RULES_LABEL = 'Правила безпечної угоди';
export const POSTING_AS_DEALER = 'Ви публікуєте як перевірений дилер';

const MONTHS_GENITIVE = [
  'січня', 'лютого', 'березня', 'квітня', 'травня', 'червня',
  'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня',
];

/** «2026-03» → «на сайті з березня 2026»; некоректне значення → ''. */
export function memberSinceLabel(value: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})$/.exec(value ?? '');
  if (!m) return '';
  const month = MONTHS_GENITIVE[Number(m[2]) - 1];
  return month ? `на сайті з ${month} ${m[1]}` : '';
}
export const ABOUT_LABEL = 'Про нас';

export const SELL_LABEL = 'Продати авто';
export const DEALER_APPLY_LABEL = 'Стати дилером';

/** Moderation term from the site settings; empty when the admin has not set it. */
export function moderationTermText(hours: number | null | undefined): string {
  return hours && hours > 0 ? `Орієнтовний строк модерації — до ${hours} год.` : '';
}

/**
 * Vehicle dictionaries (task 4.4, 10-C5 / 09-Q16): the single source for the local catalog
 * (card, filters, form, detail page) and the import catalog. Order = order in selects.
 * Keys must match the backend choices (LocalListing.FuelType, Transmission, BodyType, Condition).
 */
export const FUEL_LABELS: Record<string, string> = {
  petrol: 'Бензин', diesel: 'Дизель', electric: 'Електро', hybrid: 'Гібрид', gas: 'Газ',
};
export const TRANSMISSION_LABELS: Record<string, string> = {
  auto: 'Автомат', manual: 'Механіка', cvt: 'Варіатор', robot: 'Робот',
};
export const BODY_LABELS: Record<string, string> = {
  sedan: 'Седан', suv: 'Позашляховик', hatchback: 'Хетчбек', wagon: 'Універсал',
  coupe: 'Купе', minivan: 'Мінівен', pickup: 'Пікап', convertible: 'Кабріолет', other: 'Інше',
};
export const CONDITION_LABELS: Record<string, string> = {
  used: 'Вживаний', new: 'Новий', damaged: 'Пошкоджений',
};
/** Import catalog (`listings`): fuel types without `gas`, and lot statuses. */
export const IMPORT_FUEL_LABELS: Record<string, string> = {
  petrol: FUEL_LABELS.petrol, diesel: FUEL_LABELS.diesel,
  electric: FUEL_LABELS.electric, hybrid: FUEL_LABELS.hybrid,
};
export const IMPORT_STATUS_LABELS: Record<string, string> = {
  in_transit: 'В дорозі', in_stock: 'В наявності', sold: 'Продано',
};

/** Label lookup with a fallback to the raw value (unknown backend value must not render empty). */
export function labelOf(dict: Record<string, string>, value: string): string {
  return dict[value] ?? value;
}

/** Dictionary → `<option>` rows. */
export function optionsOf(dict: Record<string, string>): { value: string; label: string }[] {
  return Object.entries(dict).map(([value, label]) => ({ value, label }));
}
