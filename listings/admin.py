from django.contrib import admin, messages
from django.db.models import OuterRef, Subquery

from .models import Listing


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ('vehicle', 'seller', 'price', 'currency', 'channel', 'status', 'telegram_status', 'created_at')
    actions = ('publish_to_telegram',)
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
        from collections import Counter

        from telegram_bot.channel import request_publish

        results = Counter()
        for listing in queryset.select_related('vehicle'):
            post = request_publish(listing)
            results[f'{post.status}' + (f' ({post.reason})' if post.reason else '')] += 1
        summary = ', '.join(f'{k}: {v}' for k, v in sorted(results.items()))
        self.message_user(request, f'Публікація в Telegram: {summary}', messages.INFO)
