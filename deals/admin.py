from django.contrib import admin, messages
from django.db.models import Q

from core.admin_filters import PersonFilter

from .models import Deal, Review
from .services import cancel_deal_by_admin


class ReviewInline(admin.TabularInline):
    model = Review
    extra = 0
    readonly_fields = ['author', 'target', 'rating', 'text', 'created_at']
    can_delete = False


class ParticipantFilter(PersonFilter):
    title = 'Учасник угоди'
    parameter_name = 'person'

    def person_q(self, pk):
        return Q(seller=pk) | Q(buyer=pk)


@admin.register(Deal)
class DealAdmin(admin.ModelAdmin):
    list_display = ['id', 'listing', 'seller', 'buyer', 'status', 'created_at', 'confirmed_at']
    list_filter = ['status', ParticipantFilter]
    search_fields = ['seller__email', 'buyer__email', 'listing__make']
    # Status changes only through the service (transitions, locks, notifications); deals are not created by hand.
    readonly_fields = ['listing', 'seller', 'buyer', 'status', 'cancel_reason', 'created_at', 'confirmed_at']
    inlines = [ReviewInline]
    actions = ['cancel_deals']

    def has_add_permission(self, request):
        return False

    @admin.action(description='Скасувати угоду', permissions=['change'])
    def cancel_deals(self, request, queryset):
        deals = list(queryset)  # once: a list filtered by status is empty after the change
        cancelled = sum(1 for deal in deals if cancel_deal_by_admin(deal))
        skipped = len(deals) - cancelled
        self.message_user(request, f'Скасовано угод: {cancelled}.', messages.SUCCESS)
        if skipped:
            self.message_user(request, f'Пропущено (підтверджені або вже скасовані): {skipped}.', messages.WARNING)


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ['id', 'author', 'target', 'rating', 'created_at']
    list_filter = ['rating']
    search_fields = ['author__email', 'target__email']
    raw_id_fields = ['deal', 'author', 'target']
    readonly_fields = ['created_at']
