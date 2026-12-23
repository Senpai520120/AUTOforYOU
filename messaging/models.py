from django.conf import settings
from django.db import models
from django.utils import timezone

from core.uploads import SanitizedImageField, UuidUploadTo, private_media_storage


class Conversation(models.Model):
    """
    Один діалог на пару (initiator, listing).
    Для місцевих оголошень: покупець ↔ автор.
    Для імпортних: покупець ↔ адмін (всі адміни бачать через queryset).
    Унікальність пари забезпечена UniqueConstraint; NULL != NULL в SQL,
    тому (user, NULL) може повторюватись для різних типів оголошень.
    """
    initiator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='initiated_conversations',
    )
    local_listing = models.ForeignKey(
        'local_listings.LocalListing',
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='conversations',
    )
    imported_listing = models.ForeignKey(
        'listings.Listing',
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='conversations',
    )
    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name='conversations',
    )
    # Between two private people (a private ad), not with the company about an imported lot. Stored because a
    # deleted ad or lot leaves both links empty. False also covers older dialogs where it can no longer be told.
    is_private = models.BooleanField(default=False, editable=False)
    last_message_at = models.DateTimeField(default=timezone.now, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-last_message_at']
        constraints = [
            models.UniqueConstraint(
                fields=['initiator', 'local_listing'],
                name='unique_initiator_local_listing',
            ),
            models.UniqueConstraint(
                fields=['initiator', 'imported_listing'],
                name='unique_initiator_imported_listing',
            ),
        ]

    def save(self, *args, **kwargs):
        if self._state.adding and self.local_listing_id:
            self.is_private = True
        super().save(*args, **kwargs)

    def __str__(self):
        subject = self.local_listing or self.imported_listing
        return f'Conversation #{self.pk} — {subject}'


class Message(models.Model):
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_messages',
    )
    text = models.TextField(blank=True)  # empty only for a message of photos
    read_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        indexes = [models.Index(fields=['conversation', '-created_at'], name='msg_conv_created_idx')]

    def __str__(self):
        return f'Message #{self.pk} by {self.sender_id} in conv #{self.conversation_id}'


class MessageImage(models.Model):
    """9.14: a photo of a message. Private: only MessagePhotoView hands it out."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name='images')
    image = SanitizedImageField(
        upload_to=UuidUploadTo('message_photos'), storage=private_media_storage,
        max_size_setting='LOCAL_LISTING_PHOTO_MAX_SIZE_MB')
    thumbnail = SanitizedImageField(
        upload_to=UuidUploadTo('message_photos/thumbs'), storage=private_media_storage,
        max_size_setting='LOCAL_LISTING_PHOTO_MAX_SIZE_MB')

    class Meta:
        ordering = ['pk']

    def __str__(self):
        return f'Photo #{self.pk} of message #{self.message_id}'


class ContactBlock(models.Model):
    """9.14: `blocker` takes no messages or new offers from `blocked`. One row per pair and direction.

    A personal choice, unlike users.UserBlock, which is a ban by an admin.
    """
    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='contact_blocks_made')
    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='contact_blocks_received')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['blocker', 'blocked'], name='contactblock_uniq'),
            models.CheckConstraint(condition=~models.Q(blocker=models.F('blocked')), name='contactblock_not_self'),
        ]

    def __str__(self):
        return f'{self.blocker_id} blocked {self.blocked_id}'
