from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from site_settings.models import SiteSettings
from users.display import public_display_name

from .models import ContactBlock, Conversation, Message
from .safety import WARNING_KINDS, message_warnings, parse_phrases
from .services import hidden_reads_since, private_counterpart_id

User = get_user_model()


class ParticipantSerializer(serializers.ModelSerializer):
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'display_name']

    @extend_schema_field(serializers.CharField())
    def get_display_name(self, obj):
        return public_display_name(obj)


class MessageSerializer(serializers.ModelSerializer):
    sender_name = serializers.SerializerMethodField()
    warnings = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ['id', 'sender', 'sender_name', 'text', 'created_at', 'read_at', 'warnings']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # A blocked sender learns nothing about what the other side does after the block.
        since = self.context.get('hidden_reads_since')
        if since and instance.sender_id == self.context['request'].user.pk and instance.read_at \
                and instance.read_at >= since:
            data['read_at'] = None
        return data

    def get_sender_name(self, obj):
        return public_display_name(obj.sender)

    @extend_schema_field(serializers.ListField(child=serializers.ChoiceField(choices=WARNING_KINDS)))
    def get_warnings(self, obj):
        """Only for the reader of somebody else's message; `warning_phrases` turns the check on."""
        phrases = self.context.get('warning_phrases')
        if phrases is None or obj.sender_id == self.context['request'].user.pk:
            return []
        return message_warnings(obj.text, *phrases)


class ConversationSubjectMixin:
    # Title and link of the ad a dialog is about.

    def get_subject_title(self, obj):
        if obj.local_listing:
            ll = obj.local_listing
            return f'{ll.make} {ll.model} {ll.year}'
        if obj.imported_listing_id:
            try:
                v = obj.imported_listing.vehicle
                return f'{v.make} {v.model} {v.year}'
            except Exception:
                return f'Оголошення #{obj.imported_listing_id}'
        return 'Діалог'

    def get_subject_url(self, obj):
        if obj.local_listing_id:
            return f'/local/{obj.local_listing_id}'
        if obj.imported_listing_id:
            return f'/listings/{obj.imported_listing_id}'
        return '/'


class ConversationListSerializer(ConversationSubjectMixin, serializers.ModelSerializer):
    subject_title = serializers.SerializerMethodField()
    subject_url = serializers.SerializerMethodField()
    other_participant = serializers.SerializerMethodField()
    last_message_text = serializers.SerializerMethodField()
    unread_count = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = [
            'id', 'subject_title', 'subject_url',
            'other_participant', 'last_message_text',
            'last_message_at', 'unread_count',
        ]

    def _user(self):
        return self.context['request'].user

    def get_other_participant(self, obj):
        # Из prefetch participants, без запроса на каждый диалог (06-Q6).
        user = self._user()
        other = next((p for p in obj.participants.all() if p.pk != user.pk), None)
        return ParticipantSerializer(other).data if other else None

    @extend_schema_field(serializers.CharField())
    def get_last_message_text(self, obj):
        text = getattr(obj, 'last_text', None)
        return (text or '')[:100]

    @extend_schema_field(serializers.IntegerField())
    def get_unread_count(self, obj):
        return getattr(obj, 'unread', 0) or 0


class BlockStateSerializer(serializers.Serializer):
    can_block = serializers.BooleanField()
    blocked_by_me = serializers.BooleanField()


class ConversationDetailSerializer(ConversationSubjectMixin, serializers.ModelSerializer):
    subject_title = serializers.SerializerMethodField()
    subject_url = serializers.SerializerMethodField()
    participants = ParticipantSerializer(many=True, read_only=True)
    messages = serializers.SerializerMethodField()
    has_earlier = serializers.SerializerMethodField()
    block = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = [
            'id', 'subject_title', 'subject_url', 'participants', 'messages', 'has_earlier',
            'created_at', 'last_message_at', 'block',
        ]

    @extend_schema_field(BlockStateSerializer)
    def get_block(self, obj):
        # Only the reader's own block: whether the other side blocked them is not disclosed.
        user = self.context['request'].user
        other_id = private_counterpart_id(user, obj)
        return {
            'can_block': other_id is not None,
            'blocked_by_me': other_id is not None
            and ContactBlock.objects.filter(blocker_id=user.pk, blocked_id=other_id).exists(),
        }

    @extend_schema_field(MessageSerializer(many=True))
    def get_messages(self, obj):
        # Порция последних MESSAGES_PAGE_SIZE сообщений (или более ранних по ?before=) - выбирает view.
        request = self.context['request']
        context = {'request': request, 'hidden_reads_since': hidden_reads_since(request.user, obj)}
        # 9.6: ads of private sellers only; in an import dialog a prepayment to the company is part of the service.
        # Ask for the private ad: a deleted lot leaves the import dialog with both listing fields empty.
        if obj.local_listing_id is not None:
            site = SiteSettings.load()
            context['warning_phrases'] = (
                parse_phrases(site.suspicious_phrases), parse_phrases(site.card_request_phrases),
            )
        return MessageSerializer(self.context.get('messages', []), many=True, context=context).data

    @extend_schema_field(serializers.BooleanField())
    def get_has_earlier(self, obj):
        return bool(self.context.get('has_earlier', False))


class StartConversationSerializer(serializers.Serializer):
    listing_type = serializers.ChoiceField(choices=['local', 'imported'])
    listing_id = serializers.IntegerField(min_value=1)
    text = serializers.CharField(min_length=1, max_length=2000, trim_whitespace=True)


class SendMessageSerializer(serializers.Serializer):
    text = serializers.CharField(min_length=1, max_length=2000, trim_whitespace=True)
