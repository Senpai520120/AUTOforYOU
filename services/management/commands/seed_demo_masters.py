"""Demo masters for the test stand: 12 accounts with published profiles.

Works only with DEMO_SEED_ALLOWED=true (do not set it in production). Passwords are random and never printed: to
sign in as one of the masters set a password with `manage.py changepassword demo-master-1@demo.test`.
Idempotent by email: a repeated run does not touch an account that already exists.
`--clear` deletes only these 12 accounts. Dialogs that others started with them stay with their own messages.
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import ProtectedError, RestrictedError
from django.utils.crypto import get_random_string

from local_listings.management.commands.seed_demo_listings import DEMO_PHONE, DEMO_PREFIX, require_demo_allowed
from local_listings.models import City
from services.models import ProKind, ProProfile, ProService, ProStatus, ServiceCategory

WEEKDAYS = 'Пн–Пт 9:00–18:00'
SIX_DAYS = 'Пн–Сб 8:00–19:00'
BY_APPOINTMENT = 'Щодня, за попереднім записом'

# first name, last name, name in the catalogue, kind, schedule, works on site, {category slug: price from, UAH},
# what the profile says about the work
DEMO_MASTERS = [
    ('Олександр', 'Коваленко', 'Олександр Коваленко', ProKind.PRIVATE, WEEKDAYS, True,
     {'avtoelektryk': '500', 'diahnostyka': '400'}, 'Електрика та комп’ютерна діагностика легкових авто.'),
    ('Ірина', 'Мельник', 'СТО «Поворот»', ProKind.STO, SIX_DAYS, False,
     {'sto-khodova': '600', 'rozval-skhodzhennia': '700', 'shynomontazh': '450'},
     'Ходова, розвал-сходження та шиномонтаж в одному боксі.'),
    ('Василь', 'Шевченко', 'ФОП Шевченко В. М.', ProKind.FOP, WEEKDAYS, False,
     {'kuzovnyi-remont': '2000', 'zvariuvalni-roboty': '800'}, 'Кузовні та зварювальні роботи.'),
    ('Андрій', 'Бондаренко', 'Андрій Бондаренко', ProKind.PRIVATE, BY_APPOINTMENT, True,
     {'avtomekhanik': '500'}, 'Поточний ремонт двигуна та трансмісії, виїзд у межах міста.'),
    ('Наталія', 'Ткаченко', 'Майстерня «Блиск»', ProKind.FOP, SIX_DAYS, False,
     {'khimchystka-salonu': '1800', 'poliruvannia': '1500', 'deteilinh': '3000'},
     'Хімчистка салону, полірування та детейлінг.'),
    ('Сергій', 'Кравченко', 'СТО «Гараж 17»', ProKind.STO, SIX_DAYS, False,
     {'avtomekhanik': '600', 'sto-khodova': '550'}, 'Ремонт двигуна та ходової частини.'),
    ('Тарас', 'Олійник', 'Тарас Олійник', ProKind.PRIVATE, BY_APPOINTMENT, True,
     {'evakuator': '1200'}, 'Евакуатор по місту та області.'),
    ('Микола', 'Поліщук', 'ФОП Поліщук М. І.', ProKind.FOP, WEEKDAYS, False,
     {'malyarni-roboty': '2500', 'kuzovnyi-remont': '1800'}, 'Фарбування деталей із підбором кольору.'),
    ('Дмитро', 'Савченко', 'Студія «Тінь»', ProKind.FOP, SIX_DAYS, False,
     {'tonuvannia': '1000', 'avtosklo': '700'}, 'Тонування та заміна автоскла.'),
    ('Юлія', 'Марченко', 'СТО «Газ-Сервіс»', ProKind.STO, WEEKDAYS, False,
     {'hbo': '900', 'diahnostyka': '350'}, 'Обслуговування та налаштування ГБО.'),
    ('Богдан', 'Лисенко', 'Богдан Лисенко', ProKind.PRIVATE, BY_APPOINTMENT, True,
     {'shynomontazh': '400'}, 'Виїзний шиномонтаж.'),
    ('Оксана', 'Романюк', 'СТО «Південна»', ProKind.STO, SIX_DAYS, False,
     {'diahnostyka': '450', 'avtoelektryk': '600', 'avtomekhanik': '650'},
     'Діагностика, електрика та слюсарні роботи.'),
]


def demo_email(number: int) -> str:
    return f'demo-master-{number}@demo.test'


def _cities() -> list:
    active = City.objects.filter(is_active=True, region__is_active=True).select_related('region').order_by('pk')
    size = len(DEMO_MASTERS)
    cities = list(active.filter(is_major=True)[:size]) or list(active[:size])
    if not cities:
        raise CommandError('No cities in the DB: run seed_regions first.')
    return cities


def _categories() -> dict:
    slugs = {slug for master in DEMO_MASTERS for slug in master[6]}
    found = {category.slug: category for category in ServiceCategory.objects.filter(slug__in=slugs)}
    if missing := slugs - found.keys():
        raise CommandError(f'No service categories in the DB: {", ".join(sorted(missing))}')
    return found


def _create_master(email, spec, city, categories):
    first_name, last_name, display_name, kind, schedule, works_on_site, prices, about = spec
    user = get_user_model().objects.create_user(
        email=email, password=get_random_string(32), first_name=first_name, last_name=last_name,
        is_email_verified=True, account_types=['master'],
    )
    # Published by hand: workflow.publish_profile notifies the owner and expects a moderation step.
    profile = ProProfile.objects.create(
        user=user, display_name=display_name, kind=kind, phone=DEMO_PHONE, region=city.region, city=city,
        schedule=schedule, works_on_site=works_on_site, status=ProStatus.PUBLISHED,
        description=f'{DEMO_PREFIX} Тестовий профіль для перевірки сайту, майстер не справжній. {about}',
    )
    ProService.objects.bulk_create(
        ProService(profile=profile, category=categories[slug], price_from=price) for slug, price in prices.items()
    )


class Command(BaseCommand):
    help = 'Creates 12 demo masters [DEMO] (only DEMO_SEED_ALLOWED=true).'

    def add_arguments(self, parser):
        parser.add_argument('--clear', action='store_true', help='Delete only the demo master accounts')

    def handle(self, *args, **options):
        require_demo_allowed()
        emails = [demo_email(number) for number in range(1, len(DEMO_MASTERS) + 1)]
        with transaction.atomic():
            if options['clear']:
                self._clear(emails)
            else:
                self._seed(emails)

    def _seed(self, emails):
        cities, categories = _cities(), _categories()
        existing = set(get_user_model().objects.filter(email__in=emails).values_list('email', flat=True))
        for i, (email, spec) in enumerate(zip(emails, DEMO_MASTERS, strict=True)):
            if email not in existing:
                _create_master(email, spec, cities[i % len(cities)], categories)
        self.stdout.write(f'created: {len(emails) - len(existing)}, was: {len(existing)}')

    def _clear(self, emails):
        users = get_user_model().objects.filter(email__in=emails)
        count = users.count()
        try:
            users.delete()  # profiles by cascade, uploaded files — by the post_delete signals
        except (ProtectedError, RestrictedError) as exc:
            blocking = getattr(exc, 'protected_objects', None) or exc.restricted_objects
            names = ', '.join(sorted({obj._meta.label for obj in blocking}))
            raise CommandError(f'Nothing deleted: protected records refer to the demo masters ({names}).') from exc
        self.stdout.write(f'deleted: {count}')
