from django.contrib import admin, messages
from django.db.models import OuterRef, Subquery

from .lifecycle import mark_active, mark_unavailable
from .models import Listing


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'seller', 'price', 'currency', 'channel', 'status', 'availability', 'telegram_status', 'created_at')
    actions = (
        'publish_to_telegram', 'republish_to_telegram', 'remove_from_telegram', 'mark_not_actual', 'mark_actual_again', 'hide_lots', 'show_lots',
    )
    list_filter = ('status', 'availability', 'channel', 'currency', 'lot_source', 'is_demo', 'is_hidden')
    search_fields = ('vehicle__vin', 'vehicle__make', 'vehicle__model', 'seller__email')
    raw_id_fields = ('vehicle', 'seller', 'calculation')
    readonly_fields = ('availability', 'unavailable_since', 'last_seen_at', 'lot_source', 'external_id', 'is_demo', 'is_hidden')
    date_hierarchy = 'created_at'

    def get_queryset(self, request):
        from telegram_bot.models import ChannelPost

        latest = ChannelPost.objects.filter(listing=OuterRef('pk')).order_by('-updated_at', '-pk')
        return super().get_queryset(request).annotate(_tg_status=Subquery(latest.values('status')[:1]))

    def object_actions(self, request, obj):
        active = obj.availability == Listing.Availability.ACTIVE
        offer = active and not obj.is_demo and not obj.is_hidden
        allowed = {
            'mark_not_actual': active,
            'mark_actual_again': obj.availability == Listing.Availability.REMOVED,
            'hide_lots': not obj.is_hidden,
            'show_lots': obj.is_hidden,
            'publish_to_telegram': offer,
            'republish_to_telegram': offer,
            'remove_from_telegram': getattr(obj, '_tg_status', None) is not None,
        }
        return [name for name, fits in allowed.items() if fits]

    def has_publish_permission(self, request):
        # A separate right (admins group), not «change listing»: brokers/moderators cannot post (07-S1).
        return request.user.has_perm('telegram_bot.publish_channelpost')

    @admin.action(description='Позначити «вже не актуально»', permissions=['change'])
    def mark_not_actual(self, request, queryset):
        count = sum(mark_unavailable(pk, Listing.Availability.REMOVED) for pk in queryset.values_list('pk', flat=True))
        self.message_user(request, f'Знято з каталогу: {count}', messages.INFO)

    @admin.action(description='Повернути в каталог (лише зняті)', permissions=['change'])
    def mark_actual_again(self, request, queryset):
        count = sum(mark_active(pk) for pk in queryset.values_list('pk', flat=True))
        self.message_user(request, f'Повернуто в каталог: {count}', messages.INFO)

    @admin.action(description='Приховати лот (прибрати з сайту і каналу)', permissions=['change'])
    def hide_lots(self, request, queryset):
        count = queryset.update(is_hidden=True)  # their channel posts are removed by the queryset (11.9)
        self.message_user(request, f'Приховано: {count}', messages.INFO)

    @admin.action(description='Показати прихований лот', permissions=['change'])
    def show_lots(self, request, queryset):
        count = queryset.update(is_hidden=False)
        self.message_user(request, f'Знову на сайті: {count}', messages.INFO)

    @admin.display(description='Telegram')
    def telegram_status(self, obj):
        return getattr(obj, '_tg_status', None) or '—'

    @admin.action(description='Опублікувати в Telegram-канал', permissions=['publish'])
    def publish_to_telegram(self, request, queryset):
        """Explicit admin decision (5.2, 07-S1). Wholesale/express go only to the B2B channel."""
        self._publish(request, queryset, force=False)

    @admin.action(description='Опублікувати в Telegram повторно', permissions=['publish'])
    def republish_to_telegram(self, request, queryset):
        """The old post is deleted from the channel and the lot is published anew (5.2b)."""
        self._publish(request, queryset, force=True)

    @admin.action(description='Видалити з Telegram-каналу', permissions=['publish'])
    def remove_from_telegram(self, request, queryset):
        from telegram_bot.channel import REASON_REMOVED_BY_ADMIN, request_delete

        count = sum(len(request_delete(listing, REASON_REMOVED_BY_ADMIN)) for listing in queryset)
        self.message_user(request, f'Видалення з Telegram: постів у черзі {count}', messages.INFO)

    def _publish(self, request, queryset, force):
        from collections import Counter

        from telegram_bot.channel import request_publish

        results = Counter()
        # A demo or unavailable lot is not an offer and never goes to the channel (11.3).
        offers = queryset.filter(is_demo=False, is_hidden=False, availability=Listing.Availability.ACTIVE)
        results['пропущено (демо або неактуальне)'] = queryset.count() - offers.count()
        for listing in offers.select_related('vehicle'):
            post = request_publish(listing, force=force)
            results[f'{post.status}' + (f' ({post.reason})' if post.reason else '')] += 1
        summary = ', '.join(f'{k}: {v}' for k, v in sorted(results.items()) if v)
        self.message_user(request, f'Публікація в Telegram: {summary}', messages.INFO)
