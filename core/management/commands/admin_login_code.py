"""Emergency way into the admin while mail is down: prints a one-time code for one staff account."""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.core.cache.backends.locmem import LocMemCache
from django.core.management.base import BaseCommand, CommandError

from audit.models import AuditAction
from audit.services import log_action
from core import admin_code


class Command(BaseCommand):
    help = 'Prints a one-time admin sign-in code for a staff account and lifts its block after wrong tries.'

    def add_arguments(self, parser):
        parser.add_argument('email')

    def handle(self, *args, **options):
        # The web server would not see a code kept in the memory of this process.
        if isinstance(caches['default'], LocMemCache) and not settings.IS_TESTING:
            raise CommandError('The cache is not shared (REDIS_URL is empty): the site would not see the code.')
        user = get_user_model().objects.filter(
            email__iexact=options['email'], is_active=True, is_staff=True,
        ).first()
        if user is None:
            raise CommandError('No active staff account with this email.')
        log_action(None, AuditAction.ADMIN_CODE_ISSUED, user)
        admin_code.clear_wrong_tries(user)
        code = admin_code.issue_code(user)
        minutes = admin_code.CODE_TTL // 60
        self.stdout.write(f'Code: {code} (valid {minutes} minutes, one use). Sign in with the password, then enter it.')
