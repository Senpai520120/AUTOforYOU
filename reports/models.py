from django.conf import settings
from django.db import models
from django.db.models import Q, UniqueConstraint


def against_q(user) -> Q:
    """Complaints in which `user` is the one complained about: themselves, their ad, review or request."""
    return (
        Q(reported_user=user) | Q(listing__owner=user) | Q(pro_review__request__author=user)
        | Q(open_request__author=user)
    )


def involving_q(user) -> Q:
    """Complaints `user` has a side in, so they may neither see nor be told of them as a moderator."""
    return against_q(user) | Q(reporter=user)


class Report(models.Model):
    class Reason(models.TextChoices):
        SPAM = 'spam', 'Спам або реклама'
        WRONG_INFO = 'wrong_info', 'Недостовірна інформація'
        INAPPROPRIATE = 'inappropriate', 'Неприпустимий контент'
        FRAUD = 'fraud', 'Шахрайство'
        DUPLICATE = 'duplicate', 'Дублікат оголошення'
        INSULT = 'insult', 'Образи'
        # 9.28: the author's suspicion about an ad, not a checked fact.
        WANTED_OR_PLEDGE = 'wanted_or_pledge', 'Підозра на розшук або заставу'
        PROFILE_PHOTO = 'profile_photo', 'Неприйнятне фото'
        OTHER = 'other', 'Інше'

    class Status(models.TextChoices):
        NEW = 'new', 'Нова'
        REVIEWED = 'reviewed', 'Розглянута'
        DISMISSED = 'dismissed', 'Відхилена'

    class Decision(models.TextChoices):
        REJECTED = 'rejected', 'Скаргу відхилено'
        WARNING = 'warning', 'Попередження'
        BLOCKED = 'blocked', 'Акаунт заблоковано'

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='reports_sent',
        verbose_name='Скаржник',
    )
    listing = models.ForeignKey(
        'local_listings.LocalListing',
        on_delete=models.PROTECT,  # 4.3a (05-S5): complaints are evidence, they are not deleted by cascade
        null=True, blank=True,
        related_name='reports',
        verbose_name='Оголошення',
    )
    reported_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True, blank=True,
        related_name='reports_received',
        verbose_name='Скаржимося на користувача',
    )
    pro_review = models.ForeignKey(
        'services.ProReview',
        on_delete=models.PROTECT,  # evidence, like reports on listings
        null=True, blank=True,
        related_name='reports',
        verbose_name='Відгук про майстра',
    )
    open_request = models.ForeignKey(
        'services.OpenRequest',
        on_delete=models.PROTECT,  # evidence too
        null=True, blank=True,
        related_name='reports',
        verbose_name='Заявка в стрічці',
    )
    # 9.26: the dialog a complaint about a person was made from. A moderator reads it only through the complaint.
    conversation = models.ForeignKey(
        'messaging.Conversation',
        on_delete=models.RESTRICT,  # evidence too
        null=True, blank=True,
        related_name='reports',
        verbose_name='Діалог',
    )
    # The dialog as it was when it was attached: what was written later is not evidence a moderator may read.
    dialogue_last_message_id = models.PositiveBigIntegerField(null=True, blank=True, editable=False)
    # Where a complaint about a person was first made: only one made on the seller page may link there.
    from_seller_page = models.BooleanField(default=False, db_default=False, editable=False)
    reason = models.CharField(max_length=20, choices=Reason.choices, verbose_name='Причина')
    comment = models.TextField(blank=True, verbose_name='Коментар')
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.NEW, verbose_name='Статус'
    )
    decision = models.CharField(
        max_length=20, choices=Decision.choices, blank=True, default='', db_default='',
        verbose_name='Рішення модератора'
    )
    # What the check led to, for the author: True - something was done, False - no violation found,
    # None - not recorded (complaints answered before the field appeared).
    action_taken = models.BooleanField(null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Скарга'
        verbose_name_plural = 'Скарги'
        ordering = ['-created_at']
        constraints = [
            UniqueConstraint(
                fields=['reporter', 'listing'],
                condition=Q(listing__isnull=False, status='new'),
                name='unique_active_report_listing',
            ),
            UniqueConstraint(
                fields=['reporter', 'reported_user'],
                condition=Q(reported_user__isnull=False, status='new'),
                name='unique_active_report_user',
            ),
            UniqueConstraint(
                fields=['reporter', 'pro_review'],
                condition=Q(pro_review__isnull=False, status='new'),
                name='unique_active_report_pro_review',
            ),
            # A master complains about a request of the feed once, whatever the moderator decided.
            UniqueConstraint(
                fields=['reporter', 'open_request'],
                condition=Q(open_request__isnull=False),
                name='unique_report_open_request',
            ),
        ]

    def __str__(self):
        if self.listing_id:
            target = f'оголошення #{self.listing_id}'
        elif self.pro_review_id:
            target = f'відгук про майстра #{self.pro_review_id}'
        elif self.open_request_id:
            target = f'заявку в стрічці #{self.open_request_id}'
        else:
            target = f'користувач {self.reported_user_id}'
        return f'Скарга від {self.reporter.email} на {target} [{self.status}]'

    def party_ids(self) -> set[int]:
        """Accounts with a side in the complaint."""
        ids = {self.reporter_id, self.reported_user_id}
        if self.listing_id:
            ids.add(self.listing.owner_id)
        if self.pro_review_id:
            ids.add(self.pro_review.request.author_id)
        if self.open_request_id:
            ids.add(self.open_request.author_id)
        return ids - {None}

    def clean(self):
        from django.core.exceptions import ValidationError
        targets = [
            t for t in (self.listing_id, self.reported_user_id, self.pro_review_id, self.open_request_id) if t
        ]
        if not targets:
            raise ValidationError('Вкажіть оголошення, користувача, відгук або заявку.')
        if len(targets) > 1:
            raise ValidationError('Вкажіть тільки одну ціль скарги.')
