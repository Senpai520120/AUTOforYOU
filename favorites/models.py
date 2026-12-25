from django.conf import settings
from django.db import models


class Favorite(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='favorites',
    )
    local_listing = models.ForeignKey(
        'local_listings.LocalListing',
        null=True, blank=True,
        on_delete=models.CASCADE,
        related_name='favorited_by',
    )
    imported_listing = models.ForeignKey(
        'listings.Listing',
        null=True, blank=True,
        on_delete=models.CASCADE,
        related_name='favorited_by',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Обране авто'
        verbose_name_plural = 'Обрані авто'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'local_listing'],
                name='uniq_fav_user_local',
            ),
            models.UniqueConstraint(
                fields=['user', 'imported_listing'],
                name='uniq_fav_user_imported',
            ),
            # 05-Q8: exactly one target; a row with none or both breaks serialization and uniqueness
            models.CheckConstraint(
                condition=(
                    models.Q(local_listing__isnull=False, imported_listing__isnull=True)
                    | models.Q(local_listing__isnull=True, imported_listing__isnull=False)
                ),
                name='fav_exactly_one_target',
            ),
        ]

    def __str__(self):
        obj = self.local_listing or self.imported_listing
        return f'Favorite: {self.user_id} → {obj}'


class PriceDropAlert(models.Model):
    """When the savers of an ad were last told about its price (9.20): once a day at most."""
    listing = models.OneToOneField(
        'local_listings.LocalListing', on_delete=models.CASCADE, related_name='+')
    notified_at = models.DateTimeField()

    def __str__(self):
        return f'price drop alert listing={self.listing_id}'


class PriceDropNotice(models.Model):
    """One saver to be told about one price drop: written with the alert, sent by a task, purged by age."""
    listing = models.ForeignKey('local_listings.LocalListing', on_delete=models.CASCADE, related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # When the lower price became public: tells one drop of the ad from another.
    drop_at = models.DateTimeField()
    context = models.JSONField()
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['listing', 'drop_at', 'user'], name='uniq_price_drop_notice'),
        ]

    def __str__(self):
        return f'price drop notice listing={self.listing_id} user={self.user_id}'
