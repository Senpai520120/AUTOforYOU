import re
from urllib.parse import urlparse

from django.conf import settings
from rest_framework import serializers

from core.analytics import public_analytics
from core.c2c import c2c_enabled, c2c_public_posting_enabled, payments_enabled
from core.modules import module_enabled
from integrations.base import is_placeholder

from .models import SiteSettings


def carvertical_partner_url() -> str:
    """Партнёрская ссылка carVertical из .env. Пусто, плейсхолдер или не https - пустая строка (ссылки нет)."""
    url = str(getattr(settings, 'CARVERTICAL_PARTNER_URL', '') or '').strip()
    if is_placeholder(url):
        return ''
    parsed = urlparse(url)
    return url if parsed.scheme == 'https' and parsed.netloc else ''


_BOT_USERNAME_RE = re.compile(r'^[A-Za-z0-9_]{5,32}$')

# Задача 6.4: лимиты и имя бота для текстов фронта. Значения из окружения, не из модели и не из кэша.
PUBLIC_CONFIG_FIELDS = (
    'local_listing_max_active', 'local_listing_expiry_days', 'local_listing_max_photos',
    'local_listing_photo_max_size_mb', 'telegram_bot_username',
)


def telegram_bot_username() -> str:
    """Публичное имя бота без @; пусто, если не задано или не похоже на username Telegram."""
    name = str(getattr(settings, 'TELEGRAM_BOT_USERNAME', '') or '').strip().lstrip('@')
    return name if _BOT_USERNAME_RE.match(name) else ''


def public_config() -> dict:
    """Не секретные настройки из окружения (лимиты объявлений, имя бота). Токенов и ключей здесь нет."""
    return {
        'local_listing_max_active': int(settings.LOCAL_LISTING_MAX_ACTIVE),
        'local_listing_expiry_days': int(settings.LOCAL_LISTING_EXPIRY_DAYS),
        'local_listing_max_photos': int(settings.LOCAL_LISTING_MAX_PHOTOS),
        'local_listing_photo_max_size_mb': int(
            settings.LOCAL_LISTING_PHOTO_MAX_SIZE_MB or settings.UPLOAD_IMAGE_MAX_SIZE_MB
        ),
        'telegram_bot_username': telegram_bot_username(),
    }


class PublicSiteSettingsSerializer(serializers.ModelSerializer):
    """Белый список публичных полей. 6.7 добавит сюда read-only поле (c2c_enabled) не из модели."""

    owner_configured = serializers.BooleanField(read_only=True)
    announcement_text = serializers.CharField(source='current_announcement', read_only=True)
    # Единственный источник текста согласия партнёру: его же leads.services сохраняет в заявку.
    partner_consent_text = serializers.SerializerMethodField()

    # Флаги модулей (задача 2.8): только чтение, источник правды - .env, не модель.
    lots_enabled = serializers.SerializerMethodField()
    b2b_enabled = serializers.SerializerMethodField()
    dealers_enabled = serializers.SerializerMethodField()
    shipments_enabled = serializers.SerializerMethodField()
    vin_reports_enabled = serializers.SerializerMethodField()
    services_enabled = serializers.SerializerMethodField()
    service_feed_enabled = serializers.SerializerMethodField()
    service_feed_photos_enabled = serializers.SerializerMethodField()
    service_works_enabled = serializers.SerializerMethodField()
    service_booking_enabled = serializers.SerializerMethodField()
    direct_messages_enabled = serializers.SerializerMethodField()
    buy_vs_import_enabled = serializers.SerializerMethodField()
    mvs_registry_enabled = serializers.SerializerMethodField()
    dealer_feed_enabled = serializers.SerializerMethodField()
    link_import_enabled = serializers.SerializerMethodField()
    # Задача 6.7: флаги раздела C2C и платежей (из окружения через core.c2c, не из модели).
    c2c_enabled = serializers.SerializerMethodField()
    c2c_public_posting_enabled = serializers.SerializerMethodField()
    payments_enabled = serializers.SerializerMethodField()
    # Задача 3.2a: партнёрская ссылка carVertical из .env; пусто - фронт ссылку не показывает.
    carvertical_partner_url = serializers.SerializerMethodField()

    # Задача 3.5: публичные ID аналитики (только непустые). Секретов нет.
    analytics = serializers.SerializerMethodField()

    local_listing_max_active = serializers.SerializerMethodField()
    local_listing_expiry_days = serializers.SerializerMethodField()
    local_listing_max_photos = serializers.SerializerMethodField()
    local_listing_photo_max_size_mb = serializers.SerializerMethodField()
    telegram_bot_username = serializers.SerializerMethodField()

    def get_local_listing_max_active(self, obj) -> int:
        return public_config()['local_listing_max_active']

    def get_local_listing_expiry_days(self, obj) -> int:
        return public_config()['local_listing_expiry_days']

    def get_local_listing_max_photos(self, obj) -> int:
        return public_config()['local_listing_max_photos']

    def get_local_listing_photo_max_size_mb(self, obj) -> int:
        return public_config()['local_listing_photo_max_size_mb']

    def get_telegram_bot_username(self, obj) -> str:
        return telegram_bot_username()

    def get_analytics(self, obj) -> dict:
        return public_analytics()

    def get_c2c_enabled(self, obj) -> bool:
        return c2c_enabled()

    def get_c2c_public_posting_enabled(self, obj) -> bool:
        return c2c_public_posting_enabled()

    def get_payments_enabled(self, obj) -> bool:
        return payments_enabled()

    def get_lots_enabled(self, obj) -> bool:
        return module_enabled('lots')

    def get_b2b_enabled(self, obj) -> bool:
        return module_enabled('b2b')

    def get_dealers_enabled(self, obj) -> bool:
        return module_enabled('dealers')

    def get_shipments_enabled(self, obj) -> bool:
        return module_enabled('shipments')

    def get_vin_reports_enabled(self, obj) -> bool:
        return module_enabled('vin_reports')

    def get_services_enabled(self, obj) -> bool:
        return module_enabled('services')

    def get_service_feed_enabled(self, obj) -> bool:
        return module_enabled('service_feed')

    def get_service_feed_photos_enabled(self, obj) -> bool:
        return module_enabled('service_feed_photos')

    def get_service_works_enabled(self, obj) -> bool:
        return module_enabled('service_works')

    def get_service_booking_enabled(self, obj) -> bool:
        return module_enabled('service_booking')

    def get_direct_messages_enabled(self, obj) -> bool:
        return module_enabled('direct_messages')

    def get_buy_vs_import_enabled(self, obj) -> bool:
        return module_enabled('buy_vs_import')

    def get_mvs_registry_enabled(self, obj) -> bool:
        return module_enabled('mvs_registry')

    def get_dealer_feed_enabled(self, obj) -> bool:
        return module_enabled('dealer_feed')

    def get_link_import_enabled(self, obj) -> bool:
        return module_enabled('link_import')

    def get_carvertical_partner_url(self, obj) -> str:
        return carvertical_partner_url()

    def get_partner_consent_text(self, obj) -> str:
        from leads.services import PARTNER_CONSENT_TEMPLATE
        name = (obj.partner_name or '').strip()
        return PARTNER_CONSENT_TEMPLATE.format(partner=name)[:500] if name else ''

    class Meta:
        model = SiteSettings
        fields = [
            'owner_legal_form', 'owner_legal_name', 'owner_code', 'owner_address',
            'support_email', 'privacy_email', 'phone', 'manager_contact', 'telegram_channel_url', 'viber_url',
            'announcement_text', 'announcement_url',
            'partner_name', 'partner_legal_name', 'partner_service_note',
            'data_retention_years', 'log_retention_days', 'account_deletion_grace_days',
            'legal_docs_approved', 'legal_docs_updated_at',
            'legal_docs_version', 'legal_docs_reconsent_required',
            'owner_configured', 'partner_consent_text',
            'lots_enabled', 'b2b_enabled', 'dealers_enabled', 'shipments_enabled', 'vin_reports_enabled',
            'services_enabled', 'service_feed_enabled', 'service_feed_photos_enabled', 'service_works_enabled', 'service_booking_enabled',
            'direct_messages_enabled',
            'buy_vs_import_enabled',
            'mvs_registry_enabled',
            'dealer_feed_enabled',
            'link_import_enabled',
            'c2c_enabled', 'c2c_public_posting_enabled', 'payments_enabled',
            'carvertical_partner_url', 'analytics', 'prepayment_warning_text', 'phone_safety_note',
            'about_text', 'lead_response_hours', 'lead_next_steps', 'listing_check_tips',
            'listing_moderation_hours', 'home_listings_min', *PUBLIC_CONFIG_FIELDS,
        ]
        read_only_fields = [f for f in fields if f != 'partner_consent_text' and not f.endswith('_enabled')]
