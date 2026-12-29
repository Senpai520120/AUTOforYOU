"""Link a user to a Keycloak account manually (SSO-1).

Needed for privileged ones (staff, superuser, broker, moderator, admin): their login via SSO
is not linked automatically by email. Take `sub` in the Keycloak console: Users → user → ID.

    python manage.py link_oidc_user admin@example.com=0b6c...-uuid
    python manage.py link_oidc_user admin@example.com=<new sub> --replace
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from users.models import OidcIdentity


class Command(BaseCommand):
    help = 'Связывает пользователя с учёткой Keycloak: <email>=<sub>. --replace меняет уже существующую связь.'

    def add_arguments(self, parser):
        parser.add_argument('pair', help='<email>=<sub>')
        parser.add_argument('--replace', action='store_true', help='Replace the link of the user or sub if one already exists')

    def handle(self, *args, pair, replace, **options):
        email, sep, sub = pair.partition('=')
        email, sub = email.strip(), sub.strip()
        if not sep or not email or not sub:
            raise CommandError('Format: <email>=<sub>')
        try:
            user = get_user_model().objects.get(email__iexact=email)
        except get_user_model().DoesNotExist:
            raise CommandError(f'No user {email}') from None
        except get_user_model().MultipleObjectsReturned:
            raise CommandError(f'Several users with email {email} (different case): link manually') from None

        with transaction.atomic():
            get_user_model().objects.select_for_update().get(pk=user.pk)  # first, as everywhere else
            conflicts = list(
                OidcIdentity.objects.select_for_update().select_related('user').filter(Q(user=user) | Q(sub=sub))
            )
            if any(c.user_id == user.pk and c.sub == sub for c in conflicts):
                self.stdout.write(f'Already linked: {user.email} = {sub}')
                return
            if conflicts and not replace:
                found = ', '.join(f'{c.user.email}={c.sub}' for c in conflicts)
                raise CommandError(f'Link already exists ({found}). Repeat with --replace to replace it.')
            for identity in conflicts:
                identity.delete()
            OidcIdentity.objects.create(user=user, sub=sub)
        self.stdout.write(self.style.SUCCESS(f'Linked: {user.email} = {sub}'))
