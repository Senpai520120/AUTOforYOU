from collections.abc import Mapping

from rest_framework import serializers

from .models import MetricKey

PUBLIC_KEYS = (
    MetricKey.CALCULATOR_VISIT, MetricKey.LANDING_VISIT, MetricKey.MOBILE_BAR_CLICK,
    MetricKey.LEAD_FORM_START, MetricKey.LEAD_SUBMIT_ERROR,
    MetricKey.HOME_VISIT, MetricKey.HOME_CTA_HERO, MetricKey.HOME_CTA_DIRECTIONS, MetricKey.HOME_CTA_MODELS,
    MetricKey.TELEGRAM_CLICK, MetricKey.VIBER_CLICK,
)


AGENT_KEYS = (MetricKey.AI_BOT_VISIT, MetricKey.AI_REFERRAL)


class MetricEventSerializer(serializers.Serializer):
    """Whitelist: только клиентские ключи, лишние поля отклоняются."""
    key = serializers.ChoiceField(choices=[k.value for k in PUBLIC_KEYS])

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            extra = set(data) - set(self.fields)
            if extra:
                raise serializers.ValidationError({'non_field_errors': ['Зайві поля не дозволені.']})
        return super().to_internal_value(data)


class AgentVisitSerializer(MetricEventSerializer):
    """Keys only the Next.js server may send (12.6)."""
    key = serializers.ChoiceField(choices=[k.value for k in AGENT_KEYS])
