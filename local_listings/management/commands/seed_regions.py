"""
Seeding of the Ukrainian regions directory (KATOTTG).
# extended list of ~300+ cities — an incomplete KATOTTG; the full one needs the official CSV
"""
from django.core.management.base import BaseCommand

from local_listings.geo import fill_coordinates
from local_listings.models import City, Region
from local_listings.places import normalize_place_name, slugify_uk

# (oblast_name, [cities...])
# extended list of ~300+ cities — an incomplete KATOTTG; the full one needs the official CSV from the
# Ministry of Digital Transformation
_REGIONS = [
    ('Вінницька область', [
        'Вінниця', 'Жмеринка', 'Козятин', 'Могилів-Подільський', 'Бар', 'Гайсин',
        'Іллінці', 'Калинівка', 'Ладижин', 'Липовець', 'Немирів', 'Погребище',
        'Тульчин', 'Хмільник', 'Шаргород', 'Бершадь', 'Вапнярка', 'Крижопіль',
        'Тиврів', 'Тростянець', 'Ямпіль',
    ]),
    ('Волинська область', [
        'Луцьк', 'Ковель', 'Нововолинськ', 'Володимир', 'Берестечко', 'Горохів',
        'Ківерці', 'Любомль', 'Маневичі', 'Рожище', 'Камінь-Каширський', 'Турійськ',
        'Устилуг',
    ]),
    ('Дніпропетровська область', [
        'Дніпро', 'Кривий Ріг', "Кам'янське", 'Нікополь', 'Павлоград', 'Жовті Води',
        'Самар', 'Шахтарське', 'Покров', 'Синельникове', 'Тернівка',
        'Вільногірськ', 'Зеленодольськ', 'Марганець', 'Підгородне',
        "П'ятихатки",
    ]),
    ('Донецька область', [
        'Краматорськ', "Слов'янськ", 'Маріуполь', 'Бахмут', 'Костянтинівка', 'Лиман',
        'Мирноград', 'Покровськ', 'Торецьк', 'Добропілля', 'Дружківка', 'Курахове',
        'Новогродівка', 'Селидове', 'Часів Яр', 'Авдіївка', 'Вугледар',
    ]),
    ('Житомирська область', [
        'Житомир', 'Бердичів', 'Коростень', 'Малин', 'Овруч',
        'Радомишль', 'Баранівка', 'Романів', 'Хорошів', 'Звягель',
    ]),
    ('Закарпатська область', [
        'Ужгород', 'Мукачево', 'Хуст', 'Берегово', 'Виноградів', 'Іршава', 'Рахів',
        'Свалява', 'Тячів', 'Чоп',
    ]),
    ('Запорізька область', [
        'Запоріжжя', 'Мелітополь', 'Бердянськ', 'Енергодар', 'Василівка', 'Гуляйполе',
        'Дніпрорудне', "Кам'янка-Дніпровська", 'Оріхів', 'Пологи', 'Токмак',
    ]),
    ('Івано-Франківська область', [
        'Івано-Франківськ', 'Коломия', 'Калуш', 'Надвірна', 'Болехів', 'Бурштин',
        'Долина', 'Снятин', 'Яремче', 'Городенка', 'Рогатин', 'Тисмениця', 'Косів',
    ]),
    ('Київська область', [
        'Бровари', 'Бориспіль', 'Біла Церква', 'Фастів', 'Вишневе', 'Буча', 'Ірпінь',
        'Вишгород', 'Обухів', 'Переяслав', 'Васильків', 'Березань', 'Боярка',
        'Кагарлик', 'Миронівка', 'Ржищів', 'Сквира', 'Ставище', 'Тараща', 'Тетіїв',
        'Узин', 'Яготин',
    ]),
    ('Кіровоградська область', [
        'Кропивницький', 'Олександрія', "Знам'янка", 'Гайворон', 'Долинська',
        'Новоукраїнка', 'Світловодськ',
    ]),
    ('Луганська область', [
        'Сіверськодонецьк', 'Лисичанськ', 'Старобільськ', 'Рубіжне', 'Попасна',
        'Кремінна', 'Айдар',
    ]),
    ('Львівська область', [
        'Львів', 'Дрогобич', 'Стрий', 'Шептицький', 'Борислав', 'Броди', 'Буськ',
        'Городок', 'Жовква', 'Золочів', "Кам'янка-Бузька", 'Моршин', 'Мостиська',
        'Новий Розділ', 'Самбір', 'Сколе', 'Соснівка', 'Трускавець', 'Яворів',
    ]),
    ('Миколаївська область', [
        'Миколаїв', 'Первомайськ', 'Вознесенськ', 'Баштанка',
        'Новий Буг', 'Очаків', 'Снігурівка',
    ]),
    ('Одеська область', [
        'Одеса', 'Ізмаїл', 'Чорноморськ', 'Південне', 'Білгород-Дністровський', 'Балта',
        'Болград', 'Вилкове', 'Подільськ', 'Рені', 'Теплодар', 'Татарбунари',
        'Овідіополь', 'Арциз', 'Кілія', 'Сарата',
    ]),
    ('Полтавська область', [
        'Полтава', 'Кременчук', 'Лубни', 'Миргород', 'Гадяч', 'Горішні Плавні',
        'Зіньків', 'Карлівка', 'Кобеляки', 'Лохвиця', 'Пирятин', 'Хорол',
    ]),
    ('Рівненська область', [
        'Рівне', 'Дубно', 'Острог', 'Здолбунів', 'Березне', 'Вараш', 'Корець',
        'Костопіль', 'Млинів', 'Радивилів', 'Рокитне', 'Сарни',
    ]),
    ('Сумська область', [
        'Суми', 'Конотоп', 'Шостка', 'Ромни', 'Білопілля', 'Буринь', 'Глухів',
        'Кролевець', 'Лебедин', 'Охтирка', 'Путивль', 'Тростянець',
    ]),
    ('Тернопільська область', [
        'Тернопіль', 'Кременець', 'Чортків', 'Бережани', 'Борщів', 'Бучач',
        'Збараж', 'Зборів', 'Заліщики', 'Козова', 'Теребовля', 'Монастириська',
    ]),
    ('Харківська область', [
        'Харків', 'Ізюм', "Куп'янськ", 'Лозова', 'Чугуїв', 'Балаклія', 'Богодухів',
        'Валки', 'Вовчанськ', 'Дергачі', 'Зміїв', 'Берестин', 'Люботин', 'Мерефа',
        'Нова Водолага', 'Златопіль',
    ]),
    ('Херсонська область', [
        'Херсон', 'Нова Каховка', 'Гола Пристань', 'Берислав', 'Генічеськ', 'Каховка',
        'Скадовськ', 'Олешки', 'Таврійськ',
    ]),
    ('Хмельницька область', [
        'Хмельницький', "Кам'янець-Подільський", 'Шепетівка', 'Ізяслав', 'Красилів',
        'Нетішин', 'Полонне', 'Старокостянтинів', 'Волочиськ', 'Дунаївці', 'Летичів',
    ]),
    ('Черкаська область', [
        'Черкаси', 'Умань', 'Сміла', 'Золотоноша', 'Канів', 'Корсунь-Шевченківський',
        'Монастирище', 'Тальне', 'Христинівка', 'Чигирин', 'Шпола',
    ]),
    ('Чернівецька область', [
        'Чернівці', 'Новодністровськ', 'Хотин', 'Вижниця', 'Заставна', 'Кіцмань',
        'Сторожинець',
    ]),
    ('Чернігівська область', [
        'Чернігів', 'Ніжин', 'Прилуки', 'Бахмач', 'Борзна', 'Варва', 'Городня',
        'Козелець', 'Корюківка', 'Куликівка', 'Мена', 'Новгород-Сіверський',
        'Носівка', 'Остер', 'Семенівка',
    ]),
    ('місто Київ', ['Київ']),
]


class Command(BaseCommand):
    help = 'Fills the directory of regions and cities of Ukraine (300+ cities; all of them need the official KATOTTG CSV)'

    def add_arguments(self, parser):
        parser.add_argument('--clear', action='store_true', help='Delete the existing data first')
        parser.add_argument('--force', action='store_true',
                            help='Add the missing regions and cities to a directory that is not empty too')

    def handle(self, *args, **options):
        if options['clear']:
            City.objects.all().delete()
            Region.objects.all().delete()
            self.stdout.write('Cleared.')

        # 1.18 (E2): at container start the reference data is seeded only when empty; what the admin deleted does
        # not come back.
        if not options['force'] and Region.objects.exists():
            self.stdout.write('Regions: skipped, the directory is not empty (--force adds the missing ones).')
            return

        regions_created = 0
        cities_created = 0

        # 8.2: after import_katottg we do not create duplicates — matching by (region, normalized name);
        # the cities found and created from this list are major ones (a quick list without typing).
        regions_by_name = {normalize_place_name(r.name): r for r in Region.objects.all()}
        for region_name, cities in _REGIONS:
            region = regions_by_name.get(normalize_place_name(region_name))
            if region is None:
                region = Region.objects.create(name=region_name, slug=slugify_uk(region_name))
                regions_by_name[normalize_place_name(region_name)] = region
                regions_created += 1

            existing = {c.search_name or normalize_place_name(c.name): c for c in region.cities.all()}
            for city_name in cities:
                city = existing.get(normalize_place_name(city_name))
                if city is not None:
                    if not city.is_major:
                        city.is_major = True
                        city.save(update_fields=['is_major'])
                    continue
                city_slug = slugify_uk(city_name)
                if region.cities.filter(slug=city_slug).exists():
                    continue
                existing[normalize_place_name(city_name)] = City.objects.create(
                    region=region, slug=city_slug, name=city_name, is_major=True,
                )
                cities_created += 1

        fill_coordinates(City)
        self.stdout.write(
            self.style.SUCCESS(
                f'Done: {regions_created} new regions, {cities_created} new cities. '
                f'Total: {Region.objects.count()} regions, {City.objects.count()} cities.\n'
                f'# 300+ cities; all of them need the official KATOTTG CSV'
            )
        )
