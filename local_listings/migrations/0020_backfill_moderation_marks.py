from django.db import migrations
from django.db.models import F

LISTING_TYPE = 'local_listings.locallisting'


def backfill(apps, schema_editor):
    """4.3a security review: make ``moderated_at`` mean "current content approved" and turn old moderator/ban hides
    into ``blocked``, so the owner cannot bring them back through hidden -> active.

    * hidden listings that were hidden by a moderator (audit ``listing.hide``) or whose owner is banned become
      ``blocked`` (source ``report`` / ``user_ban``); ``status_before_block`` is "active" only for a report/moderator hide of
      unedited approved content (otherwise "pending"), and "hidden" for a ban (unban never publishes);
    * pending, rejected and hidden-after-edit (``updated_at > moderated_at``) listings lose ``moderated_at``.
    Uses ``.update()`` so ``updated_at`` stays as it was.
    """
    LocalListing = apps.get_model('local_listings', 'LocalListing')
    AuditLog = apps.get_model('audit', 'AuditLog')

    hidden = LocalListing.objects.filter(status='hidden')
    hidden_ids = {str(pk) for pk in hidden.values_list('pk', flat=True)}
    moderator_hidden = set()
    if hidden_ids:
        moderator_hidden = set(AuditLog.objects.filter(
            action='listing.hide', target_type=LISTING_TYPE, target_id__in=hidden_ids,
        ).values_list('target_id', flat=True))
    for listing in hidden.select_related('owner'):
        # edited = changed after approval; computed before anything is converted
        edited = listing.moderated_at is not None and listing.updated_at > listing.moderated_at
        approved = listing.moderated_at is not None and not edited
        extra = {}
        if str(listing.pk) in moderator_hidden:
            source, reason = 'report', 'Приховано модератором до введення статусу «заблоковано».'
            before = 'active' if approved else 'pending'
            if not approved:
                extra['moderated_at'] = None
        elif listing.owner.is_banned:
            # the ban could hide only active/pending, but the owner may have hidden/edited meanwhile: keep it
            # hidden, so unban never publishes it
            source, reason = 'user_ban', 'Блокування користувача до введення статусу «заблоковано».'
            before = 'hidden'
            if edited:
                extra['moderated_at'] = None
        else:
            continue
        LocalListing.objects.filter(pk=listing.pk).update(
            status='blocked', blocked_source=source, blocked_reason=reason, blocked_at=listing.updated_at,
            status_before_block=before, **extra,
        )

    LocalListing.objects.filter(status__in=['pending', 'rejected']).update(moderated_at=None)
    LocalListing.objects.filter(status='hidden', moderated_at__isnull=False, updated_at__gt=F('moderated_at')) \
        .update(moderated_at=None)


def noop(apps, schema_editor):
    # Irreversible by nature: the old values of moderated_at / status are overwritten and cannot be recovered;
    # the new state is a valid state for the previous code too, so rollback does nothing.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('local_listings', '0019_deactivate_renew_tariff'),
        ('audit', '0002_listing_lifecycle'),
        ('users', '0007_customuser_is_banned_is_email_verified'),
    ]
    operations = [migrations.RunPython(backfill, noop)]
