/**
 * Задача 13.11: тест-аудит «страниц-сирот» и unit-тесты lib/sections.ts.
 * Без браузера и без поднятого стека: читает исходники (как «JSON-LD: побудова розмітки без браузера» в seo.spec.ts).
 * Запуск без стека: npx playwright test orphans.spec.ts --project=chromium --no-deps
 */
import fs from 'fs';
import path from 'path';
import { test, expect } from './fixtures';
import {
  flagsFrom,
  flagsFromSettings,
  footerColumns,
  sectionsFor,
  visibleSections,
  type SectionContent,
  type SectionFlags,
  type SectionPlace,
  type SectionUser,
} from '../lib/sections';

const ROOT = path.join(__dirname, '..');

// ---------------------------------------------------------------------------
// Allowlist: страницы без входящей ссылки из UI. Каждая запись — с причиной.
// Новая страница без ссылки и без записи здесь роняет тест.
// ---------------------------------------------------------------------------
const ALLOWLIST: Record<string, string> = {
  '/verify-email': 'открывается только по ссылке из письма подтверждения email',
  '/password-reset/confirm': 'открывается только по ссылке из письма сброса пароля',
};

// ---------------------------------------------------------------------------
// Маршруты и входящие ссылки из исходников
// ---------------------------------------------------------------------------
function walk(dir: string, out: string[] = []): string[] {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.name === 'node_modules' || e.name === '.next') continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, out);
    else if (/\.(tsx?|mdx?)$/.test(e.name) && !/\.(stories|spec|test)\./.test(e.name)) out.push(p);
  }
  return out;
}

const rel = (p: string) => path.relative(ROOT, p).split(path.sep).join('/');

/** frontend/app/(g)/a/[id]/page.tsx → /a/[id] */
function routeOf(file: string): string {
  const segs = rel(file).replace(/^app\//, '').replace(/\/?page\.tsx$/, '').split('/')
    .filter(s => s && !/^\(.*\)$/.test(s));
  return '/' + segs.join('/');
}

const HREF_RE = /(?:\bhref\s*[=:]\s*\{?\s*|\b(?:push|replace|redirect)\(\s*)(["'`])(\/[^"'`]*)\1?/g;

/** Нормализация найденной ссылки: без ?query/#hash, `${...}` → `[]`. null — ссылку не разобрать. */
function normalizeHref(raw: string): string | null {
  const noDyn = raw.replace(/\$\{[^}]*\}/g, '[]');
  const p = noDyn.split(/[?#]/)[0].replace(/\/+$/, '') || '/';
  if (p.startsWith('//') || p.startsWith('/[]')) return null;
  return p;
}

function matches(route: string, link: string): boolean {
  const r = route.split('/');
  const l = link.split('/');
  if (r.length !== l.length) return false;
  return r.every((seg, i) => (/^\[.+\]$/.test(seg) ? l[i] !== '' : seg === l[i]));
}

function collect() {
  const pages = walk(path.join(ROOT, 'app')).filter(f => /\/page\.tsx$/.test(f.split(path.sep).join('/')));
  const routes = pages.map(f => ({ file: f, route: routeOf(f) }));
  const links: { href: string; file: string }[] = [];
  for (const dir of ['app', 'components', 'lib']) {
    for (const file of walk(path.join(ROOT, dir))) {
      const src = fs.readFileSync(file, 'utf-8');
      for (const m of src.matchAll(HREF_RE)) {
        const href = normalizeHref(m[2]);
        if (href) links.push({ href, file });
      }
    }
  }
  return { routes, links };
}

/** Страницы без входящей ссылки. Ссылка из собственного файла страницы (пагинация, «назад») не считается. */
export function findOrphans(routes: { file: string; route: string }[], links: { href: string; file: string }[]): string[] {
  return routes
    .filter(r => !links.some(l => l.file !== r.file && matches(r.route, l.href)))
    .map(r => r.route)
    .sort();
}

test.describe('Страницы-сироты (13.11, без браузера)', () => {
  test('у каждой app/**/page.tsx есть входящая ссылка из UI или запись в allowlist', () => {
    const { routes, links } = collect();
    expect(routes.length).toBeGreaterThan(30);
    const orphans = findOrphans(routes, links).filter(r => !(r in ALLOWLIST));
    expect(orphans, `Нет входящей ссылки и нет в allowlist: ${orphans.join(', ')}`).toEqual([]);
  });

  test('allowlist не устарел: запись удаляется, когда ссылка появилась или страница исчезла', () => {
    const { routes, links } = collect();
    const orphans = new Set(findOrphans(routes, links));
    const known = new Set(routes.map(r => r.route));
    const stale = Object.keys(ALLOWLIST).filter(r => !known.has(r) || !orphans.has(r));
    expect(stale, `Устаревшие записи allowlist: ${stale.join(', ')}`).toEqual([]);
  });

  test('сопоставление динамических маршрутов и групп', () => {
    expect(routeOf(path.join(ROOT, 'app/(shop)/listings/[id]/page.tsx'))).toBe('/listings/[id]');
    expect(routeOf(path.join(ROOT, 'app/page.tsx'))).toBe('/');
    expect(matches('/listings/[id]', normalizeHref('/listings/${id}?x=1')!)).toBe(true);
    expect(matches('/listings/[id]', '/listings')).toBe(false);
    expect(matches('/about', '/about/x')).toBe(false);
  });

  test('страница без ссылки определяется как сирота', () => {
    const f = path.join(ROOT, 'app/new-feature/page.tsx');
    const g = path.join(ROOT, 'app/other/page.tsx');
    expect(findOrphans(
      [{ file: f, route: '/new-feature' }, { file: g, route: '/other' }],
      [{ href: '/other', file: g }, { href: '/new-feature', file: f }],
    )).toEqual(['/new-feature', '/other']);
  });
});

// ---------------------------------------------------------------------------
// Unit: lib/sections.ts
// ---------------------------------------------------------------------------
const NONE_FLAGS: SectionFlags = { c2cEnabled: false, c2cSocial: false, lotsEnabled: false, dealersEnabled: false, shipmentsEnabled: false, b2bEnabled: false };
const NONE_CONTENT: SectionContent = { landings: false, howItWorks: false, about: false };
const PLACES: SectionPlace[] = ['header', 'mobile', 'footer', 'home', 'cabinet'];

/** href-ы пункта в месте показа. */
const hrefs = (flags: SectionFlags, user: SectionUser | null, content: SectionContent, place: SectionPlace) =>
  sectionsFor(visibleSections(flags, user, content), place).map(s => s.href);

test.describe('visibleSections (13.11, без браузера)', () => {
  test('всё выключено, аноним: только безусловные плитки кабинета', () => {
    for (const place of ['header', 'mobile', 'home'] as const) {
      expect(hrefs(NONE_FLAGS, null, NONE_CONTENT, place), place).toEqual([]);
    }
    // В подвале безусловный только «Калькулятор».
    expect(hrefs(NONE_FLAGS, null, NONE_CONTENT, 'footer')).toEqual(['/calculator']);
    expect(hrefs(NONE_FLAGS, null, NONE_CONTENT, 'cabinet')).toEqual([
      '/me/profile', '/me/notifications', '/me/leads', '/me/calculations',
      '/me/trusted-shops', '/me/security', '/me/telegram', '/me/data',
    ]);
  });

  test('lots_enabled: появляется «Лоти» → /listings в шапке и мобильном меню, иначе нет нигде', () => {
    const on = visibleSections({ ...NONE_FLAGS, lotsEnabled: true }, null, NONE_CONTENT);
    expect(on.find(s => s.id === 'lots')).toMatchObject({ href: '/listings', label: 'Лоти' });
    for (const place of PLACES) {
      const has = sectionsFor(on, place).some(s => s.href === '/listings');
      expect(has, place).toBe(place === 'header' || place === 'mobile');
    }
    expect(visibleSections(NONE_FLAGS, null, NONE_CONTENT).some(s => s.href === '/listings')).toBe(false);
  });

  test('c2c_enabled: «Каталог Україна» (/ua) в шапке, мобильном меню, подвале и на главной', () => {
    for (const place of PLACES) {
      const has = hrefs({ ...NONE_FLAGS, c2cEnabled: true }, null, NONE_CONTENT, place).includes('/ua');
      expect(has, `on ${place}`).toBe(place !== 'cabinet');
      expect(hrefs(NONE_FLAGS, null, NONE_CONTENT, place).includes('/ua'), `off ${place}`).toBe(false);
    }
  });

  test('c2c social: плитки переписки, поисков, объявлений, сделок только при включённом social', () => {
    const social = ['/me/messages', '/me/saved-searches', '/me/local-listings', '/me/deals'];
    const on = hrefs({ ...NONE_FLAGS, c2cEnabled: true, c2cSocial: true }, null, NONE_CONTENT, 'cabinet');
    const seeding = hrefs({ ...NONE_FLAGS, c2cEnabled: true, c2cSocial: false }, null, NONE_CONTENT, 'cabinet');
    for (const h of social) {
      expect(on, h).toContain(h);
      expect(seeding, h).not.toContain(h);
    }
  });

  test('лендинги: /prigon в шапке, мобильном меню и футере только при опубликованных лендингах', () => {
    for (const place of PLACES) {
      const on = hrefs(NONE_FLAGS, null, { ...NONE_CONTENT, landings: true }, place).includes('/prigon');
      expect(on, `on ${place}`).toBe(place === 'header' || place === 'mobile' || place === 'footer');
      expect(hrefs(NONE_FLAGS, null, NONE_CONTENT, place).includes('/prigon'), `off ${place}`).toBe(false);
    }
  });

  test('ImportStep/FaqItem: /how-it-works и FAQ в футере, «Детальніше» на главной — только при публикации', () => {
    const on = { ...NONE_CONTENT, howItWorks: true };
    expect(hrefs(NONE_FLAGS, null, on, 'footer')).toEqual(['/how-it-works', '/calculator', '/how-it-works#faq-block-title']);
    expect(hrefs(NONE_FLAGS, null, on, 'home')).toEqual(['/how-it-works']);
    expect(hrefs(NONE_FLAGS, null, NONE_CONTENT, 'footer').filter(h => h.startsWith('/how-it-works'))).toEqual([]);
    expect(hrefs(NONE_FLAGS, null, NONE_CONTENT, 'home')).toEqual([]);
  });

  test('about_text: /about только в футере и только при заполненном тексте', () => {
    for (const place of PLACES) {
      const on = hrefs(NONE_FLAGS, null, { ...NONE_CONTENT, about: true }, place).includes('/about');
      expect(on, `on ${place}`).toBe(place === 'footer');
      expect(hrefs(NONE_FLAGS, null, NONE_CONTENT, place).includes('/about'), `off ${place}`).toBe(false);
    }
  });

  test('роль: «Заявки» (/broker/leads) у broker и admin-роли в шапке, мобильном меню и кабинете; у buyer и анонима нет', () => {
    const users: [SectionUser | null, boolean][] = [
      [{ role: 'broker' }, true],
      [{ role: 'buyer', is_admin_role: true }, true],
      [{ role: 'buyer' }, false],
      [{ role: 'dealer' }, false],
      [null, false],
    ];
    for (const [u, expected] of users) {
      for (const place of ['header', 'mobile', 'cabinet'] as const) {
        expect(hrefs(NONE_FLAGS, u, NONE_CONTENT, place).includes('/broker/leads'), `${JSON.stringify(u)} ${place}`).toBe(expected);
      }
      for (const place of ['footer', 'home'] as const) {
        expect(hrefs(NONE_FLAGS, u, NONE_CONTENT, place).includes('/broker/leads'), `${JSON.stringify(u)} ${place}`).toBe(false);
      }
    }
  });

  test('порядок в шапке: каталог, пригон, лоти, заявки', () => {
    expect(hrefs(
      { ...NONE_FLAGS, c2cEnabled: true, c2cSocial: true, lotsEnabled: true, dealersEnabled: true }, { role: 'broker' },
      { landings: true, howItWorks: true, about: true }, 'header',
    )).toEqual(['/ua', '/prigon', '/listings', '/broker/leads']);
  });

  test('flagsFrom / flagsFromSettings', () => {
    expect(flagsFrom({ enabled: true, social: false }, true)).toEqual({ ...NONE_FLAGS, c2cEnabled: true, lotsEnabled: true });
    expect(flagsFrom({ enabled: false, social: false }, false, false, true, true)).toMatchObject({ shipmentsEnabled: true, b2bEnabled: true });
    expect(flagsFrom({ enabled: true, social: false }, true, true).dealersEnabled).toBe(true);
    expect(flagsFromSettings(null)).toEqual(NONE_FLAGS);
    expect(flagsFromSettings({ c2c_enabled: true, c2c_public_posting_enabled: true, lots_enabled: true, dealers_enabled: true }))
      .toEqual({ ...NONE_FLAGS, c2cEnabled: true, c2cSocial: true, lotsEnabled: true, dealersEnabled: true });
    expect(flagsFromSettings({ shipments_enabled: true, b2b_enabled: true })).toEqual({ ...NONE_FLAGS, shipmentsEnabled: true, b2bEnabled: true });
    // «засів»: каталог виден, social закрыт; подача без c2c_enabled social не открывает
    expect(flagsFromSettings({ c2c_enabled: true, c2c_public_posting_enabled: false }).c2cSocial).toBe(false);
    expect(flagsFromSettings({ c2c_enabled: false, c2c_public_posting_enabled: true }).c2cSocial).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// Unit: плитки кабинета по флагам и ролям (13.14)
// ---------------------------------------------------------------------------
const cabinet = (flags: Partial<SectionFlags>, user: SectionUser | null) =>
  hrefs({ ...NONE_FLAGS, ...flags }, user, NONE_CONTENT, 'cabinet');

test.describe('плитки кабинета (13.14, без браузера)', () => {
  const buyer: SectionUser = { role: 'buyer', is_verified_dealer: false };
  const dealer: SectionUser = { role: 'dealer', is_verified_dealer: true };

  test('/b2b: только verified dealer И b2b_enabled', () => {
    expect(cabinet({ b2bEnabled: true }, dealer)).toContain('/b2b');
    expect(cabinet({ b2bEnabled: false }, dealer)).not.toContain('/b2b');
    expect(cabinet({ b2bEnabled: true }, buyer)).not.toContain('/b2b');
    // роль dealer без верификации (и admin-роль без верификации) плитку не получают
    expect(cabinet({ b2bEnabled: true }, { role: 'dealer', is_verified_dealer: false })).not.toContain('/b2b');
    expect(cabinet({ b2bEnabled: true }, { role: 'admin', is_admin_role: true })).not.toContain('/b2b');
    expect(cabinet({ b2bEnabled: true }, null)).not.toContain('/b2b');
  });

  test('/me/shipments: только при shipments_enabled, для любой роли', () => {
    expect(cabinet({ shipmentsEnabled: true }, buyer)).toContain('/me/shipments');
    expect(cabinet({ shipmentsEnabled: true }, dealer)).toContain('/me/shipments');
    expect(cabinet({ shipmentsEnabled: false }, buyer)).not.toContain('/me/shipments');
    expect(cabinet({ shipmentsEnabled: false }, dealer)).not.toContain('/me/shipments');
  });

  test('/dealers/apply: dealers_enabled и пользователь не verified dealer', () => {
    expect(cabinet({ dealersEnabled: true }, buyer)).toContain('/dealers/apply');
    expect(cabinet({ dealersEnabled: true }, dealer)).not.toContain('/dealers/apply');
    expect(cabinet({ dealersEnabled: false }, buyer)).not.toContain('/dealers/apply');
    expect(cabinet({ dealersEnabled: true }, { role: 'dealer', is_verified_dealer: false })).toContain('/dealers/apply');
  });

  test('/me/favorites: видна при лотах или полном C2C (c2cSocial); в режиме «засів» без лотов скрыта', () => {
    expect(cabinet({}, buyer)).not.toContain('/me/favorites');
    expect(cabinet({ lotsEnabled: true }, buyer)).toContain('/me/favorites');
    expect(cabinet({ c2cEnabled: true }, buyer)).not.toContain('/me/favorites');
    expect(cabinet({ c2cEnabled: true, c2cSocial: true }, buyer)).toContain('/me/favorites');
  });

  test('новые плитки только в кабинете, не в шапке/подвале/главной', () => {
    const all = { ...NONE_FLAGS, shipmentsEnabled: true, b2bEnabled: true, dealersEnabled: true };
    for (const place of ['header', 'mobile', 'home'] as const) {
      const h = hrefs(all, dealer, NONE_CONTENT, place);
      expect(h, place).not.toContain('/b2b');
      expect(h, place).not.toContain('/me/shipments');
    }
  });
});

// ---------------------------------------------------------------------------
// Unit: колонки подвала (13.13)
// ---------------------------------------------------------------------------
const columnsOf = (flags: SectionFlags, content: SectionContent) =>
  footerColumns(visibleSections(flags, null, content)).map(c => [c.id, c.links.map(l => l.href)] as const);

test.describe('footerColumns (13.13, без браузера)', () => {
  test('всё выключено: только «Покупцям → Калькулятор», пустые колонки не возвращаются', () => {
    expect(columnsOf(NONE_FLAGS, NONE_CONTENT)).toEqual([['buyers', ['/calculator']]]);
  });

  test('всё включено: порядок колонок и ссылок', () => {
    expect(columnsOf(
      { ...NONE_FLAGS, c2cEnabled: true, c2cSocial: true, lotsEnabled: true, dealersEnabled: true },
      { landings: true, howItWorks: true, about: true },
    )).toEqual([
      ['buyers', ['/prigon', '/calculator', '/ua', '/how-it-works', '/how-it-works#faq-block-title']],
      ['sellers', ['/sell']],
      ['dealers', ['/dealers/apply']],
      ['company', ['/about']],
    ]);
  });

  test('dealers_enabled: колонка «Дилерам» с /dealers/apply только при флаге', () => {
    expect(columnsOf({ ...NONE_FLAGS, dealersEnabled: true }, NONE_CONTENT)).toContainEqual(['dealers', ['/dealers/apply']]);
    expect(columnsOf(NONE_FLAGS, NONE_CONTENT).map(([id]) => id)).not.toContain('dealers');
    for (const place of PLACES) {
      if (place === 'footer') continue;
      expect(hrefs({ ...NONE_FLAGS, dealersEnabled: true }, null, NONE_CONTENT, place), place).not.toContain('/dealers/apply');
    }
  });

  test('c2c_enabled: «Продавцям» (/sell) и «Каталог» в «Покупцям» только при флаге', () => {
    const on = columnsOf({ ...NONE_FLAGS, c2cEnabled: true }, NONE_CONTENT);
    expect(on).toContainEqual(['sellers', ['/sell']]);
    expect(on).toContainEqual(['buyers', ['/calculator', '/ua']]);
    expect(columnsOf(NONE_FLAGS, NONE_CONTENT).map(([id]) => id)).not.toContain('sellers');
  });

  test('about_text: колонка «Компанія» со ссылкой только при заполненном тексте', () => {
    expect(columnsOf(NONE_FLAGS, { ...NONE_CONTENT, about: true })).toContainEqual(['company', ['/about']]);
    expect(columnsOf(NONE_FLAGS, NONE_CONTENT).map(([id]) => id)).not.toContain('company');
  });
});
