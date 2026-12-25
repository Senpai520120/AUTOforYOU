from django.conf import settings
from django.db import models


class SavedSearchKind(models.TextChoices):
    LOCAL = 'local', 'Оголошення по Україні'
    LOT = 'lot', 'Лоти під пригон'


class SavedSearchFrequency(models.TextChoices):
    INSTANT = 'instant', 'Одразу'
    DAILY = 'daily', 'Раз на день'


# What a search without its own choice does: ads were checked once a day, lots every few minutes.
DEFAULT_FREQUENCY = {
    SavedSearchKind.LOCAL: SavedSearchFrequency.DAILY,
    SavedSearchKind.LOT: SavedSearchFrequency.INSTANT,
}


class SavedSearchQuerySet(models.QuerySet):
    def of_frequency(self, frequency):
        # By their own choice or by the default of their kind.
        kinds = [kind for kind, default in DEFAULT_FREQUENCY.items() if default == frequency]
        return self.filter(models.Q(frequency=frequency) | models.Q(frequency='', kind__in=kinds))

    def to_alert(self, kind):
        """Searches that may write: the owner asked for it and the account is neither banned nor being deleted."""
        return self.filter(
            kind=kind, notify=True,
            user__is_active=True, user__is_banned=False, user__deleted_at__isnull=True,
            user__deletion_scheduled_at__isnull=True,
        )


class SavedSearch(models.Model):
    Kind = SavedSearchKind
    objects = SavedSearchQuerySet.as_manager()

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='saved_searches',
    )
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=5, choices=SavedSearchKind.choices, default=SavedSearchKind.LOCAL)
    filters = models.JSONField(help_text='Filter params of the catalog of `kind` (dict)')
    notify = models.BooleanField(default=True, help_text='Надсилати алерти про нові авто')
    # E-mail about matches is asked for per search; the unsubscribe link of a letter switches it off.
    email = models.BooleanField(default=False, db_default=False)
    # Empty = the default of the kind. "Off" (paused) is notify=False.
    frequency = models.CharField(
        max_length=7, choices=SavedSearchFrequency.choices, blank=True, default='', db_default='')
    last_notified_at = models.DateTimeField(null=True, blank=True)
    # When an instant search of ads wrote during the last day, for the daily limit of its owner.
    alerted_at = models.JSONField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    # Ads already reported to this search: a repeated approval must not report them again.
    sent_listings = models.ManyToManyField(
        'local_listings.LocalListing', related_name='+', blank=True, editable=False)
    # Matching cursor of a lot search: up to when new lots were looked through.
    checked_at = models.DateTimeField(null=True, blank=True, editable=False)
    # Set when alerts are switched on again or the filters change: older lots are not reported.
    notify_since = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = 'Збережений пошук'
        verbose_name_plural = 'Збережені пошуки'
        ordering = ['-created_at']

    @property
    def effective_frequency(self) -> str:
        return self.frequency or DEFAULT_FREQUENCY[self.kind]

    def __str__(self):
        return f'SavedSearch #{self.pk}: {self.name} ({self.user_id})'


class LotAlert(models.Model):
    """One lot reported to one user. Unique, so a retry or a parallel run cannot report it twice."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='lot_alerts')
    # Kept when the search is deleted: the row still counts for deduplication and the daily limit.
    search = models.ForeignKey(SavedSearch, on_delete=models.SET_NULL, null=True, related_name='lot_alerts')
    listing = models.ForeignKey('listings.Listing', on_delete=models.CASCADE, related_name='+')
    # Lots of one message share it; the daily limit counts messages.
    batch = models.UUIDField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    # How many times and when a message that stayed unsent was queued again.
    resends = models.PositiveSmallIntegerField(default=0, editable=False)
    resent_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'listing'], name='uniq_lot_alert_user_listing')]
        indexes = [
            models.Index(fields=['user', 'created_at'], name='lot_alert_user_created_idx'),
            models.Index(fields=['created_at'], condition=models.Q(sent_at__isnull=True), name='lot_alert_unsent_idx'),
        ]
