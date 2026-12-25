from rest_framework import serializers

from .models import Payment
from .services import NOT_PAID, REPEATABLE_STATUSES


class LiqPayCheckoutSerializer(serializers.Serializer):
    """
    Вхід старого загального checkout (закритий флагом PAYMENTS_LEGACY_CHECKOUT_ENABLED, задача 1.15).

    Клієнт задає тільки опис, listing_id і purpose. order_id генерує сервер (клієнтський ігнорується: перевірка
    унікальності розкривала б існування чужих замовлень), сума і валюта - серверні (payments.services.legacy_price_for),
    server_url/result_url будує build_liqpay_urls: amount, currency, order_id, server_url, result_url з запиту
    ігноруються (F2, F5). Наявність і власника листингу перевіряє view.
    """

    description = serializers.CharField(max_length=255, allow_blank=True, default='')
    listing_id = serializers.IntegerField()
    purpose = serializers.ChoiceField(choices=Payment.Purpose.choices)


HELD_LABEL = 'Гроші отримано, LiqPay завершує перевірку'
STATUS_LABELS = {
    Payment.Status.PENDING: 'Очікує оплати',
    Payment.Status.FAILED: 'Відхилено',
    Payment.Status.COMPLETED: 'Оплачено',
    Payment.Status.REVERSED: 'Повернено',
}


class PaymentHistorySerializer(serializers.ModelSerializer):
    """Own payment history row (task 4.9): an explicit whitelist, no LiqPay fields, no email, no keys."""

    purpose_label = serializers.CharField(source='get_purpose_display', read_only=True)
    status_label = serializers.SerializerMethodField()
    can_repeat = serializers.SerializerMethodField()
    tariff = serializers.SerializerMethodField()
    local_listing_id = serializers.SerializerMethodField()
    local_listing_title = serializers.SerializerMethodField()

    class Meta:
        model = Payment
        fields = (
            'order_id', 'created_at', 'purpose', 'purpose_label', 'description', 'amount', 'currency',
            'status', 'status_label', 'can_repeat', 'tariff', 'local_listing_id', 'local_listing_title',
        )
        read_only_fields = fields

    def get_status_label(self, obj) -> str:
        if obj.status == Payment.Status.FAILED and obj.liqpay_status == NOT_PAID:
            return 'Не оплачено'
        if obj.is_held:
            return HELD_LABEL
        return STATUS_LABELS.get(obj.status, obj.get_status_display())

    def get_can_repeat(self, obj) -> bool:
        return (obj.status == Payment.Status.FAILED and obj.liqpay_status in REPEATABLE_STATUSES
                and self._listing(obj) is not None)

    def get_tariff(self, obj) -> str | None:
        return obj.tariff.name if obj.tariff_id else None

    @staticmethod
    def _listing(obj):
        """The listing, or None if it is gone (hard-deleted or soft-deleted by the owner)."""
        listing = obj.local_listing if obj.local_listing_id else None
        if listing is None or listing.status == listing.Status.DELETED:
            return None
        return listing

    def get_local_listing_id(self, obj) -> int | None:
        listing = self._listing(obj)
        return listing.pk if listing else None

    def get_local_listing_title(self, obj) -> str | None:
        listing = self._listing(obj)
        return f'{listing.make} {listing.model} {listing.year}' if listing else None


class PaymentReceiptSerializer(PaymentHistorySerializer):
    """9.14: confirmation of one completed payment. Not a fiscal receipt; no data beyond the history row."""

    paid_at = serializers.DateTimeField(source='applied_at', read_only=True, allow_null=True)

    class Meta(PaymentHistorySerializer.Meta):
        fields = (*PaymentHistorySerializer.Meta.fields, 'paid_at')
        read_only_fields = fields
