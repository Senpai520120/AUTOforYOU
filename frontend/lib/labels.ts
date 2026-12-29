import type { LeadStatus } from './types';

/** Labels of the request statuses for the client (step 6, task 2.3). */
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

/**
 * Consents (task 1.14): the texts of the 18+ checkbox and errors, so as not to scatter them across
 * components.
 */
export const COOKIE_SETTINGS_LABEL = 'Налаштування cookie';
export const AGE_18_LABEL = 'Мені виповнилося 18 років';
export const AGE_18_REQUIRED = 'Підтвердіть, що вам виповнилося 18 років';

/** Trust pages (task 2.13). */
export const CUSTOMS_LABEL = 'Розмитнення авто';
export const SERVICES_LABEL = 'Майстри';
export const PRICES_LABEL = 'Ціни на послуги';
export const CASES_LABEL = 'План і факт';
export const BLOG_LABEL = 'Блог';
export const HOW_IT_WORKS_LABEL = 'Як працює пригон';
export const FAQ_LABEL = 'Питання та відповіді';
export const HOW_IT_WORKS_SOON = "Інформація скоро з'явиться";
export const CALC_COST_LABEL = 'Розрахувати вартість';

/** Page names for the breadcrumbs (task 9.54). */
export const HOME_LABEL = 'Головна';
export const CALCULATOR_LABEL = 'Калькулятор вартості';
export const LANDING_INDEX_LABEL = 'Пригон авто з США';

/** Unified names (task 10.18): the catalog section. */
export const CATALOG_LABEL = 'Авто в Україні';

/** Labels of the bottom mobile panel of the card (6.6): they are clarified at acceptance, in one place. */
export const MOBILE_BAR_LABELS = {
  call: 'Подзвонити',
  write: 'Написати',
  calculate: 'Розрахувати',
  lead: 'Залишити заявку',
} as const;

/** Seller trust (task 8.6). */
export const VERIFIED_DEALER_LABEL = 'Перевірений дилер';
export const DEALER_PAGE_LABEL = 'Сторінка автосалону';
export const DEALER_NOT_FOUND = 'Автосалон не знайдено';
export const SELLER_ALL_LISTINGS_LABEL = 'Усі оголошення продавця';
export const SELLER_NOT_FOUND = 'Продавця не знайдено';
export const SAFE_DEAL_RULES_LABEL = 'Правила безпечної угоди';
export const POSTING_AS_DEALER = 'Ви публікуєте як перевірений дилер';

const MONTHS_GENITIVE = [
  'січня', 'лютого', 'березня', 'квітня', 'травня', 'червня',
  'липня', 'серпня', 'вересня', 'жовтня', 'листопада', 'грудня',
];

/** «2026-03» → «на сайті з березня 2026»; an invalid value → ''. */
export function memberSinceLabel(value: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})$/.exec(value ?? '');
  if (!m) return '';
  const month = MONTHS_GENITIVE[Number(m[2]) - 1];
  return month ? `на сайті з ${month} ${m[1]}` : '';
}
/** 9.65: where a private ad's car was brought from and how many doors it has. */
export type ImportOrigin = 'usa' | 'europe' | 'korea';
export const IMPORT_ORIGIN_LABELS: Record<ImportOrigin, string> = { usa: 'США', europe: 'Європа', korea: 'Корея' };
export const IMPORT_ORIGIN_FROM: Record<ImportOrigin, string> = { usa: 'Зі США', europe: 'З Європи', korea: 'З Кореї' };
export const IMPORT_ORIGIN_BADGES: Record<ImportOrigin, string> = {
  usa: 'Пригнано зі США · VIN вказано · зі слів продавця',
  europe: 'Пригнано з Європи · зі слів продавця',
  korea: 'Пригнано з Кореї · зі слів продавця',
};
export const DOORS_LABEL = 'Кількість дверей';
export const DOOR_COUNTS = [2, 3, 4, 5];

export const ABOUT_LABEL = 'Про нас';
export const CONTACTS_LABEL = 'Контакти';

export const SELL_LABEL = 'Продати авто';

/** The two hero scenarios (13.16); wording waits for the owner's confirmation. */
export const HERO_LABELS = {
  importTab: 'Пригнати з США',
  catalogTab: 'Купити в Україні',
  price: 'Ціна лоту, $',
  fuel: 'Паливо',
  engine: 'Об’єм двигуна, л',
  year: 'Рік випуску',
  moreMakes: 'Показати ще',
  calculate: 'Порахувати вартість',
  manager: 'Підібрати авто з менеджером',
  make: 'Марка',
  priceMax: 'Ціна до, грн',
  find: 'Знайти авто',
} as const;

/** Home page blocks (13.19). */
export const TELEGRAM_BLOCK_LABELS = {
  heading: 'Нові авто і зміни ціни — у Telegram',
  bot: 'Відкрити бота',
  channel: 'Канал',
} as const;
export const CABINET_TEASER_LABELS = {
  anonymousHeading: 'З акаунтом нові розрахунки та заявки зберігаються в кабінеті',
  anonymousAction: 'Зареєструватися',
  continueHeading: 'Продовжити',
  continueAction: 'Мої розрахунки',
} as const;

/** Header sections and the mobile menu (13.12). */
export const NAV_MENU_LABELS = {
  catalog: 'Авто в Україні',
  import: 'Ціни за моделями',
  masters: 'Майстри',
  calculator: 'Калькулятор',
  more: 'Ще',
  howItWorks: 'Як це працює',
  lots: 'Лоти з аукціонів',
} as const;

/** The signed-in user's menu (13.12). */
export const ACCOUNT_MENU_LABELS = {
  trigger: 'Кабінет',
  dashboard: 'Кабінет',
  leads: 'Мої заявки на пригон',
  masterRequests: 'Заявки від клієнтів',
  requestFeed: 'Стрічка заявок',
  calculations: 'Мої розрахунки',
  favorites: 'Обране',
  listings: 'Мої оголошення',
  messages: 'Повідомлення',
  notifications: 'Сповіщення',
  telegram: 'Telegram',
  brokerLeads: 'Заявки клієнтів',
  wholesale: 'Оптові лоти',
  logout: 'Вийти',
} as const;
export const DEALER_APPLY_LABEL = 'Стати дилером';
export const TRUSTED_SHOPS_LABEL = 'Мої контакти СТО';

/** The cabinet line «Ви вказали: …»; a private person gets no line. */
export const DECLARED_TYPE_LABELS = {
  master: 'майстер',
  dealer: 'продаю авто як бізнес',
  importer: 'приганяю авто з-за кордону',
} as const;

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
export const DRIVE_LABELS: Record<string, string> = {
  front: 'Передній', rear: 'Задній', awd: 'Повний',
};
export const COLOR_LABELS: Record<string, string> = {
  black: 'Чорний', white: 'Білий', gray: 'Сірий', silver: 'Сріблястий', blue: 'Синій', red: 'Червоний',
  green: 'Зелений', brown: 'Коричневий', beige: 'Бежевий', yellow: 'Жовтий', orange: 'Помаранчевий', other: 'Інший',
};
/** Seller's answers (8.3); nothing is shown while the answer is unknown. */
export const customsLabel = (v: boolean | null | undefined) => (v == null ? '' : v ? 'Розмитнене' : 'Не розмитнене');
export const accidentLabel = (v: boolean | null | undefined) => (v == null ? '' : v ? 'Після ДТП' : 'Без ДТП');
export const taxiLabel = (v: boolean | null | undefined) => (v == null ? '' : v ? 'Був у таксі' : 'Не був у таксі');
export const exchangeLabel = (v: boolean | null | undefined) => (v == null ? '' : v ? 'Можливий' : 'Без обміну');
const KW_PER_HP = 0.7355;
export const powerLabel = (hp: number) => `${hp} к.с. (${Math.round(hp * KW_PER_HP)} кВт)`;

/** Import catalog (`listings`): fuel types without `gas`, and lot statuses. */
export const IMPORT_FUEL_LABELS: Record<string, string> = {
  petrol: FUEL_LABELS.petrol, diesel: FUEL_LABELS.diesel,
  electric: FUEL_LABELS.electric, hybrid: FUEL_LABELS.hybrid,
};
export const IMPORT_STATUS_LABELS: Record<string, string> = {
  in_transit: 'В дорозі', in_stock: 'В наявності', sold: 'Продано',
};

/** The catalog of auction lots; «Ціни за моделями» in the menu is the page of models. */
export const LOTS_LABEL = 'Лоти з аукціонів';

export const LOT_FILTER_LABELS = {
  status: 'Статус', fuel: 'Паливо', maxPrice: 'Макс. ціна ($)', noLimit: 'без обмеження',
  search: 'Пошук', searchHint: 'марка, VIN', all: 'Всі',
} as const;

/** Damage of a lot as sources write it (lower case). */
const DAMAGE_LABELS: Record<string, string> = {
  'front end': 'передня частина', 'front': 'передня частина', 'rear end': 'задня частина', 'rear': 'задня частина',
  'side': 'бокова частина', 'all over': 'по всьому кузову', 'roof': 'дах', 'undercarriage': 'днище',
  'minor': 'незначні', 'minor dent/scratches': 'дрібні вм’ятини та подряпини', 'normal wear': 'звичайний знос',
  'hail': 'град', 'water/flood': 'затоплення', 'burn': 'пожежа', 'rollover': 'перекидання',
  'vandalism': 'вандалізм', 'mechanical': 'механічні',
};

/** An unknown value stays as the source wrote it. */
export function damageLabel(value: string): string {
  return DAMAGE_LABELS[value.trim().toLowerCase()] ?? value;
}

/** 11.3 / 11.8: a lot its source no longer offers. */
export const AVAILABILITY_LABELS = { removed: 'Вже не актуально', sold: 'Авто продано' } as const;
export const DEMO_LOT_LABEL = 'Демо';
export const DEMO_LOT_NOTE = 'Демонстраційний лот: це не пропозиція продажу, ціна та дані вигадані.';

/** Dictionary → `<option>` rows. */
export function optionsOf(dict: Record<string, string>): { value: string; label: string }[] {
  return Object.entries(dict).map(([value, label]) => ({ value, label }));
}
