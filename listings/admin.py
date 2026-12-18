from django.contrib import admin, messages
from django.db.models import OuterRef, Subquery

from .models import Listing


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'seller', 'price', 'currency', 'channel', 'status', 'telegram_status', 'created_at')
    actions = ('publish_to_telegram', 'republish_to_telegram', 'remove_from_telegram')
    list_filter = ('status', 'channel', 'currency')
    search_fields = ('vehicle__vin', 'vehicle__make', 'vehicle__model', 'seller__email')
    raw_id_fields = ('vehicle', 'seller', 'calculation')
    date_hierarchy = 'created_at'

    def get_queryset(self, request):
        from telegram_bot.models import ChannelPost

        latest = ChannelPost.objects.filter(listing=OuterRef('pk')).order_by('-updated_at', '-pk')
        return super().get_queryset(request).annotate(_tg_status=Subquery(latest.values('status')[:1]))

    def has_publish_permission(self, request):
        # A separate right (admins group), not «change listing»: brokers/moderators cannot post (07-S1).
        return request.user.has_perm('telegram_bot.publish_channelpost')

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
        for listing in queryset.select_related('vehicle'):
            post = request_publish(listing, force=force)
            results[f'{post.status}' + (f' ({post.reason})' if post.reason else '')] += 1
        summary = ', '.join(f'{k}: {v}' for k, v in sorted(results.items()))
        self.message_user(request, f'Публікація в Telegram: {summary}', messages.INFO)
