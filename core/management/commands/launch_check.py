"""Launch readiness summary (task 7.7a). Read-only: writes nothing to the DB, makes no calls to external
services.

    docker compose exec backend python manage.py launch_check

Exit code 0 - required settings are filled in (warnings are allowed), 1 - there are errors.
Secret values are not printed. WAVE-2 mode (`--wave 2`) is task 7.7b.
"""
from django.core.management.base import BaseCommand, CommandError

from core import launch

LABELS = {
    launch.ERROR: 'ПОМИЛКА',
    launch.WARNING: 'УВАГА  ',
    launch.OK: 'OK     ',
    launch.INFO: 'ІНФО   ',
}


class Command(BaseCommand):
    help = 'Перевіряє готовність до запуску: змінні, прапорці, інтеграції, тарифи, налаштування сайту, бекапи.'

    def add_arguments(self, parser):
        parser.add_argument('--wave', type=int, choices=(1, 2), default=1,
                            help='Режим перевірки: 1 - ВОЛНА-1 (за замовчуванням), 2 - ВОЛНА-2 (задача 7.7b).')
        parser.add_argument('--seed-threshold', type=int, default=None,
                            help='Поріг «засіву»: мінімум активних оголошень при C2C_ENABLED=true '
                                 '(за замовчуванням змінна C2C_SEED_THRESHOLD).')
        parser.add_argument('--quiet-ok', action='store_true', help='Do not print OK lines.')

    def handle(self, *args, **options):
        if options['wave'] != 1:
            raise CommandError('Режим 2 (ВОЛНА-2) - задача 7.7b, у цій версії недоступний.')
        findings = launch.run_checks(wave=1, seed_threshold=options['seed_threshold'])
        styles = {
            launch.ERROR: self.style.ERROR, launch.WARNING: self.style.WARNING,
            launch.OK: self.style.SUCCESS, launch.INFO: lambda s: s,
        }
        self.stdout.write('Перевірка готовності до запуску (режим ВОЛНА-1)')
        for finding in findings:
            if options['quiet_ok'] and finding.level == launch.OK:
                continue
            self.stdout.write(styles[finding.level](f'[{LABELS[finding.level]}] {finding.text}'))
        errors = sum(1 for f in findings if f.level == launch.ERROR)
        warnings = sum(1 for f in findings if f.level == launch.WARNING)
        self.stdout.write(f'Підсумок: помилок {errors}, warnings {warnings}.')
        if errors:
            raise CommandError('The site is NOT ready for launch: fix the errors above.', returncode=1)
        self.stdout.write(self.style.SUCCESS('All settings required for launch are filled in.'))
