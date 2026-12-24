from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.http import Http404
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from core.c2c import c2c_public_posting_enabled
from local_listings.models import LocalListing
from messaging.models import Conversation
from messaging.services import private_counterpart_id

from .models import Report

LISTING_NOT_FOUND = 'Оголошення не знайдено.'
DUPLICATE_REPORT_TEXT = 'Ви вже подали скаргу на це оголошення.'


def _checked_comment(value):
    limit = settings.REPORT_COMMENT_MAX_LENGTH
    if len(value) > limit:
        raise serializers.ValidationError(f'Коментар не довше {limit} символів.')
    return value


def _raise_if_duplicate(text: str, **pair) -> None:
    """After an IntegrityError: say «already reported» only when an open complaint of this pair really exists."""
    if Report.objects.filter(status=Report.Status.NEW, **pair).exists():
        raise serializers.ValidationError(text)


class ReportCreateSerializer(serializers.ModelSerializer):
    """Жалоба на объявление (4.13, B8/B9).

    B9: принимается только ACTIVE-объявление; несуществующее и недоступное (pending, hidden, rejected, ...)
    дают один и тот же 404 «Оголошення не знайдено.» - по ответу не узнать, есть ли скрытое объявление.
    ``reported_user`` от клиента не принимается: нарушитель - владелец объявления (админка берёт его из
    ``listing.owner``), жалоба на произвольного пользователя без объявления невозможна.
    """
    listing = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    comment = serializers.CharField(required=False, allow_blank=True, default='')

    class Meta:
        model = Report
        fields = ['id', 'listing', 'reason', 'comment']

    def validate_reason(self, value):
        if value == Report.Reason.INSULT:  # about a person's messages, not about an ad
            raise serializers.ValidationError('Оберіть причину зі списку.')
        return value

    def validate_comment(self, value):
        return _checked_comment(value)

    def validate_listing(self, value):
        # 6.7: жалоба на C2C-объявление закрыта при выключенном разделе и в засеве (404, как у middleware).
        if not c2c_public_posting_enabled():
            raise Http404
        listing = LocalListing.objects.filter(pk=value, status=LocalListing.Status.ACTIVE).first()
        if listing is None:
            raise NotFound(LISTING_NOT_FOUND)
        return listing

    def validate(self, attrs):
        reporter = self.context['request'].user
        listing = attrs['listing']
        if listing.owner_id == reporter.pk:
            raise serializers.ValidationError('Не можна поскаржитися на власне оголошення.')
        if Report.objects.filter(reporter=reporter, listing=listing, status=Report.Status.NEW).exists():
            raise serializers.ValidationError(DUPLICATE_REPORT_TEXT)
        return attrs

    def create(self, validated_data):
        validated_data['reporter'] = self.context['request'].user
        try:
            with transaction.atomic():
                return super().create(validated_data)
        except IntegrityError:
            # 05-Q16: two parallel requests passed validate(); the unique constraint decides, answer 400 not 500
            _raise_if_duplicate(
                DUPLICATE_REPORT_TEXT, reporter=validated_data['reporter'], listing=validated_data['listing'])
            raise

    def to_representation(self, instance):
        return {
            'id': instance.pk, 'listing': instance.listing_id,
            'reason': instance.reason, 'comment': instance.comment,
        }



USER_REPORT_REASONS = (Report.Reason.FRAUD, Report.Reason.SPAM, Report.Reason.INSULT, Report.Reason.OTHER)
USER_NOT_FOUND = 'Користувача не знайдено.'
CONVERSATION_NOT_FOUND = 'Діалог не знайдено.'
DUPLICATE_USER_REPORT_TEXT = 'Ви вже подали скаргу на цього користувача.'
COMMENT_SEPARATOR = '\n---\n'


class UserReportCreateSerializer(serializers.Serializer):
    """9.26: complaint about a person, from a dialog (``conversation``) or from the seller's page (``user``).

    The reported account is never taken from the client for a dialog: it is the other private person of it.
    Anything the reporter may not see answers 404, so ids cannot be probed.
    """
    user = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    conversation = serializers.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    reason = serializers.ChoiceField(choices=[(r.value, r.label) for r in USER_REPORT_REASONS])
    comment = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_comment(self, value):
        return _checked_comment(value)

    def validate(self, attrs):
        if ('user' in attrs) == ('conversation' in attrs):
            raise serializers.ValidationError('Вкажіть користувача або діалог.')
        if attrs['reason'] == Report.Reason.OTHER and not attrs['comment']:
            raise serializers.ValidationError({'comment': ['Опишіть, що сталося.']})
        reporter = self.context['request'].user
        if 'conversation' in attrs:
            conversation = Conversation.objects.filter(pk=attrs['conversation'], participants=reporter).first()
            if conversation is None:
                raise NotFound(CONVERSATION_NOT_FOUND)
            target_id = private_counterpart_id(reporter, conversation)
            if target_id is None:
                raise serializers.ValidationError('У цьому діалозі скарга на користувача недоступна.')
        else:
            conversation, target_id = None, attrs['user']
            if target_id != reporter.pk and not _has_seller_page(target_id):
                raise NotFound(USER_NOT_FOUND)
        if target_id == reporter.pk:
            raise serializers.ValidationError('Не можна поскаржитися на себе.')
        return {
            'reporter': reporter, 'reported_user_id': target_id, 'conversation': conversation,
            'reason': attrs['reason'], 'comment': attrs['comment'],
        }

    def create(self, validated_data):
        pair = {'reporter': validated_data['reporter'], 'reported_user_id': validated_data['reported_user_id']}
        conversation = validated_data['conversation']
        try:
            with transaction.atomic():
                existing = Report.objects.select_for_update().filter(status=Report.Status.NEW, **pair).first()
                last_message_id = None
                if conversation is not None:
                    last_message_id = conversation.messages.aggregate(last=Max('pk'))['last'] or 0
                if existing is None:
                    return Report.objects.create(
                        dialogue_last_message_id=last_message_id, from_seller_page=conversation is None,
                        **validated_data)
                made_here = (existing.from_seller_page if conversation is None
                             else existing.conversation_id == conversation.pk)
                if made_here:
                    raise serializers.ValidationError(DUPLICATE_USER_REPORT_TEXT)
                # One open complaint per pair. A complaint from another place is added to it without saying so:
                # "already reported" would tell that the person of this dialog is the seller of that page.
                if conversation is not None and existing.conversation_id is None:
                    existing.conversation = conversation
                    existing.dialogue_last_message_id = last_message_id
                existing.comment = _with_later_complaint(
                    existing.comment, validated_data['reason'], validated_data['comment'])
                existing.save(update_fields=['conversation', 'dialogue_last_message_id', 'comment'])
                return existing
        except IntegrityError:
            # two parallel requests both found no open complaint; the unique constraint decides
            _raise_if_duplicate(DUPLICATE_USER_REPORT_TEXT, **pair)
            raise

    def to_representation(self, instance):
        # What was sent and nothing of the row: an id or the merged comment would tell of an earlier complaint.
        return {'reason': self.validated_data['reason'], 'comment': self.validated_data['comment']}


def _with_later_complaint(comment: str, reason: str, added_comment: str) -> str:
    """The first comment plus the reason and comment given with the dialog, within the length limit.

    What was said last is kept whole; the earlier text gives way.
    """
    limit = settings.REPORT_COMMENT_MAX_LENGTH
    label = Report.Reason(reason).label
    added = (f'{label}: {added_comment}' if added_comment else label)[:limit]
    if comment.endswith(added):
        return comment  # the same words sent again must not push the earlier ones out
    earlier = comment[:max(limit - len(added) - len(COMMENT_SEPARATOR), 0)]
    return COMMENT_SEPARATOR.join(filter(None, (earlier, added)))


def _has_seller_page(user_id: int) -> bool:
    return bool(users_with_seller_page([user_id]))


def users_with_seller_page(user_ids) -> set[int]:
    """The same accounts the public seller page shows (local_listings.views.SellerPublicView)."""
    if not user_ids or not c2c_public_posting_enabled():
        return set()
    users = get_user_model().objects.filter(pk__in=user_ids, is_active=True, deleted_at__isnull=True)
    return set(users.filter(
        Q(local_listings__status=LocalListing.Status.ACTIVE) | Q(reviews_received__isnull=False),
    ).values_list('pk', flat=True))
