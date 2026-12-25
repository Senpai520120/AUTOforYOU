from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from rest_framework import serializers

from core.phones import normalize_phone
from leads.validators import CONTROL_CHARS, CONTROL_CHARS_MESSAGE, CONTROL_CHARS_MULTILINE

from .models import TEXT_MAX_LENGTH, MessageTopic

_REPLY_TO_MESSAGE = 'Вкажіть email або телефон, наприклад +380 67 123 45 67.'


class ContactMessageCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    reply_to = serializers.CharField(max_length=254)
    topic = serializers.ChoiceField(choices=MessageTopic.choices)
    text = serializers.CharField(max_length=TEXT_MAX_LENGTH)
    consent = serializers.BooleanField()

    def validate_name(self, value):
        if CONTROL_CHARS.search(value):
            raise serializers.ValidationError(CONTROL_CHARS_MESSAGE)
        return value

    def validate_reply_to(self, value):
        try:
            if '@' in value:
                validate_email(value)
                return value
            return normalize_phone(value)
        except DjangoValidationError:
            raise serializers.ValidationError(_REPLY_TO_MESSAGE)

    def validate_text(self, value):
        if CONTROL_CHARS_MULTILINE.search(value):
            raise serializers.ValidationError(CONTROL_CHARS_MESSAGE)
        return value

    def validate_consent(self, value):
        if value is not True:
            raise serializers.ValidationError('Потрібна згода на обробку персональних даних.')
        return value
