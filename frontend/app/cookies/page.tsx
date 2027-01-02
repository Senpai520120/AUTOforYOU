import type { Metadata } from 'next';
import { buildMetadata } from '@/lib/seo';
import Link from 'next/link';
import CookieSettings from '@/components/ui/CookieSettings';
import LegalPage from '@/components/legal/LegalPage';
import { getSiteSettings } from '@/lib/site-settings';

export const metadata: Metadata = buildMetadata({
  title: 'Політика щодо файлів cookie та сховища браузера',
  description:
    'Які cookie та дані браузера використовує AUTOforYOU, навіщо вони потрібні та як керувати згодою.',
  path: '/cookies',
});

export const dynamic = 'force-dynamic';

export default async function CookiesPage() {
  const s = await getSiteSettings();
  const ga4 = !!s?.analytics?.ga4_id;
  const posthog = !!s?.analytics?.posthog_key;
  const cf = !!s?.analytics?.cloudflare_token;
  return (
    <LegalPage title="Політика щодо файлів cookie та сховища браузера" settings={s}>
        <section>
          <h2 className="text-xl font-medium text-foreground mb-2">1. Що ми використовуємо</h2>
          <p>
            Для входу в акаунт сайт використовує <strong>файли cookie</strong> з позначкою{' '}
            <strong>HttpOnly</strong>: їх читає лише наш сервер, скрипти на сторінці доступу до них
            не мають. Окремо в сховищі браузера (<strong>localStorage</strong>) зберігається
            ваш вибір щодо cookie, а якщо ви обрали «Прийняти всі» — ще й номери переглянутих приватних
            оголошень і чернетку вашого оголошення. З точки зору захисту персональних даних до обох технологій
            застосовуються ті самі вимоги, тому ми розкриваємо їх разом.
          </p>
        </section>

        <section>
          <h2 className="text-xl font-medium text-foreground mb-2">2. Дані у сховищі браузера</h2>

          <h3 className="font-medium text-foreground mt-4 mb-1">
            Необхідні для роботи сайту (згода не потрібна)
          </h3>
          <div className="overflow-x-auto">
            <table className="w-full text-sm border-collapse border border-border rounded">
              <thead className="bg-muted">
                <tr>
                  <th className="border border-border px-3 py-2 text-left">Назва</th>
                  <th className="border border-border px-3 py-2 text-left">Технологія</th>
                  <th className="border border-border px-3 py-2 text-left">Мета</th>
                  <th className="border border-border px-3 py-2 text-left">Термін</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td className="border border-border px-3 py-2 font-mono">access</td>
                  <td className="border border-border px-3 py-2">cookie, HttpOnly</td>
                  <td className="border border-border px-3 py-2">Токен доступу до акаунта</td>
                  <td className="border border-border px-3 py-2">15 хвилин (налаштовується)</td>
                </tr>
                <tr>
                  <td className="border border-border px-3 py-2 font-mono">refresh</td>
                  <td className="border border-border px-3 py-2">cookie, HttpOnly</td>
                  <td className="border border-border px-3 py-2">Продовження сесії без повторного входу. Надсилається лише на адреси входу й виходу</td>
                  <td className="border border-border px-3 py-2">7 днів (налаштовується)</td>
                </tr>
                <tr>
                  <td className="border border-border px-3 py-2 font-mono">has_session</td>
                  <td className="border border-border px-3 py-2">cookie</td>
                  <td className="border border-border px-3 py-2">Позначка «ви увійшли» без токена — щоб не робити зайвих запитів, коли ви не в акаунті</td>
                  <td className="border border-border px-3 py-2">7 днів (налаштовується)</td>
                </tr>
                <tr>
                  <td className="border border-border px-3 py-2 font-mono">csrftoken</td>
                  <td className="border border-border px-3 py-2">cookie</td>
                  <td className="border border-border px-3 py-2">Захист від підроблених запитів (CSRF) від імені вашого акаунта</td>
                  <td className="border border-border px-3 py-2">1 рік</td>
                </tr>
                <tr>
                  <td className="border border-border px-3 py-2 font-mono">cookie_consent</td>
                  <td className="border border-border px-3 py-2">localStorage</td>
                  <td className="border border-border px-3 py-2">Запам&apos;ятовує ваш вибір на цій сторінці</td>
                  <td className="border border-border px-3 py-2">до очищення браузера</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p className="text-sm text-muted-foreground mt-2">
            Cookie <span className="font-mono">access</span> і <span className="font-mono">refresh</span>{' '}
            видаляються під час виходу з акаунта, а сесія скасовується на сервері.
          </p>

          <h3 className="font-medium text-foreground mt-6 mb-1">
            Нещодавно переглянуті оголошення
          </h3>
          <p className="text-sm">
            Лише якщо ви обрали «Прийняти всі»: у <strong>localStorage</strong> під назвою{' '}
            <span className="font-mono">recently_viewed_listings</span> зберігаються номери не більш
            як 12 приватних оголошень, які ви відкривали, щоб показати блок «Ви переглядали». Щоб
            його показати, сайт запитує ці оголошення за номерами; сам список ми не зберігаємо.
            Якщо ви оберете «Лише необхідні» або відкличете згоду, список видаляється.
          </p>

          <h3 className="font-medium text-foreground mt-6 mb-1">
            Чернетка оголошення
          </h3>
          <p className="text-sm">
            Лише якщо ви обрали «Прийняти всі»: у <strong>localStorage</strong> під назвою{' '}
            <span className="font-mono">listing_draft:…</span> (з номером вашого акаунта) зберігаються поля
            незаповненої до кінця форми оголошення, зокрема VIN і опис, без фото та телефону. На сервер
            чернетка не надсилається. Вона видаляється після надсилання оголошення, під час виходу з
            акаунта, якщо ви оберете «Лише необхідні» чи відкличете згоду, а також під час першого
            відвідування сайту після 7 днів без змін.
          </p>

          <h3 className="font-medium text-foreground mt-6 mb-1">
            Cookie адміністративної панелі
          </h3>
          <div className="overflow-x-auto">
            <table className="w-full text-sm border-collapse border border-border rounded">
              <thead className="bg-muted">
                <tr>
                  <th className="border border-border px-3 py-2 text-left">Назва</th>
                  <th className="border border-border px-3 py-2 text-left">Мета</th>
                  <th className="border border-border px-3 py-2 text-left">Термін</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td className="border border-border px-3 py-2 font-mono">sessionid</td>
                  <td className="border border-border px-3 py-2">Сесія адміністратора</td>
                  <td className="border border-border px-3 py-2">2 тижні</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p className="text-sm text-muted-foreground mt-2">
            Cookie <span className="font-mono">sessionid</span> встановлюється лише при відвідуванні{' '}
            <span className="font-mono">/admin</span> і не стосується звичайних користувачів сайту.
          </p>

          <h3 className="font-medium text-foreground mt-6 mb-1">
            Аналітичні та рекламні (потребують згоди)
          </h3>
          {ga4 && (
            <p className="text-sm">
              <strong>Аналітичні (Google Analytics 4)</strong> вмикаються лише після того, як ви
              оберете «Прийняти всі». Вони рахують відвідування та дії на сайті (розрахунок,
              заявка, реєстрація) без передачі імені, телефону чи email. До вашого вибору і
              після «Лише необхідні» скрипт Google не завантажується.
            </p>
          )}
          {posthog && (
            <p className="text-sm mt-3">
              <strong>Аналітичні (PostHog, сервери в ЄС)</strong> вмикаються лише після того, як ви
              оберете «Прийняти всі». Вони рахують відвідування сторінок, натискання на елементи та
              дії на сайті (розрахунок, заявка, реєстрація). Тексти сторінок, введені вами дані, імʼя,
              телефон чи email не передаються; як і кожен сервер, до якого звертається браузер, PostHog
              отримує вашу IP-адресу. До вашого вибору і після «Лише необхідні» код PostHog не
              запускається і запитів до нього немає.
            </p>
          )}
          {ga4 || posthog ? (
            <>
              <div className="overflow-x-auto mt-2">
                <table className="w-full text-sm border-collapse border border-border rounded">
                  <thead className="bg-muted">
                    <tr>
                      <th className="border border-border px-3 py-2 text-left">Назва</th>
                      <th className="border border-border px-3 py-2 text-left">Мета</th>
                      <th className="border border-border px-3 py-2 text-left">Термін</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ga4 && (
                      <tr>
                        <td className="border border-border px-3 py-2 font-mono">_ga, _ga_*</td>
                        <td className="border border-border px-3 py-2">Відрізняє відвідувачів у статистиці (Google)</td>
                        <td className="border border-border px-3 py-2">до 2 років</td>
                      </tr>
                    )}
                    {posthog && (
                      <>
                        <tr>
                          <td className="border border-border px-3 py-2 font-mono">ph_*_posthog</td>
                          <td className="border border-border px-3 py-2">Відрізняє відвідувачів у статистиці (PostHog): localStorage</td>
                          <td className="border border-border px-3 py-2">до відкликання згоди</td>
                        </tr>
                        <tr>
                          <td className="border border-border px-3 py-2 font-mono">__ph_opt_in_out_*, ph_*_window_id</td>
                          <td className="border border-border px-3 py-2">Стан згоди та розрізнення вкладок (PostHog): localStorage і sessionStorage</td>
                          <td className="border border-border px-3 py-2">до відкликання згоди або закриття вкладки</td>
                        </tr>
                      </>
                    )}
                  </tbody>
                </table>
              </div>
              <p className="text-sm text-muted-foreground mt-2">
                Після відкликання згоди ці дані видаляються, а відправка припиняється.
              </p>
            </>
          ) : (
            <p className="text-sm">
              <strong>Наразі не використовуються.</strong> Аналітичні cookie на сайті не
              встановлюються. Якщо ми їх підключимо, вони запрацюють лише після вашого вибору
              «Прийняти всі».
            </p>
          )}
          {cf && (
            <p className="text-sm mt-3">
              <strong>Cloudflare Web Analytics</strong> — статистика відвідувань без cookie та
              без збереження даних у браузері. Згоди на cookie не потребує, але Cloudflare обробляє вашу IP-адресу та адресу сторінки, щоб порахувати відвідування.
            </p>
          )}
        </section>

        <section>
          <h2 className="text-xl font-medium text-foreground mb-2">3. Сторонні сервіси</h2>
          <p>Сайт звертається до зовнішніх сервісів лише в таких випадках:</p>
          <ul className="list-disc list-inside space-y-1 ml-4">
            <li>
              <strong>Telegram</strong> — якщо ви самостійно прив&apos;язали акаунт. Передається
              лише ваш <span className="font-mono">telegram_id</span>.
            </li>
            <li>
              <strong>LiqPay</strong> — при оплаті платних послуг просування оголошень. Платіжні
              дані вводяться на стороні LiqPay, ми їх не отримуємо і не зберігаємо.
            </li>
            <li>
              <strong>Зображення</strong> — фото оголошень можуть завантажуватися з зовнішніх
              сховищ. При цьому ваш браузер звертається до цих сховищ напряму.
            </li>
          </ul>
        </section>

        <section>
          <h2 className="text-xl font-medium text-foreground mb-2">4. Ваш вибір</h2>
          <p className="mb-4">
            Ви можете змінити або відкликати згоду будь-коли. Вимкнення необхідних даних
            неможливе — без них не працює вхід в акаунт.
          </p>
          <CookieSettings />
          <p className="mt-4 text-sm">
            Очистити сховище повністю можна також через налаштування вашого браузера.
          </p>
        </section>

        <section>
          <h2 className="text-xl font-medium text-foreground mb-2">5. Зміни</h2>
          <p>
            Ця Політика може оновлюватися. Актуальна версія завжди доступна на цій сторінці.
            Дивіться також{' '}
            <Link href="/privacy" className="text-link hover:underline">
              Політику конфіденційності
            </Link>
            .
          </p>
        </section>

    </LegalPage>
  );
}
