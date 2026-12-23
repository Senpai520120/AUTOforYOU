from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q

from local_listings.models import BlockedSource, LocalListing
from local_listings.moderation_notify import notify_listing_hidden
from local_listings.services import BLOCKABLE_STATUSES, block_listing
from users.admin import ask_reason
from users.services import BLOCK_REASON_REQUIRED, block_user

from .models import Report
from .services import close_listing_reports, close_report


@admin.action(permissions=['change'], description='Сховати оголошення + закрити скаргу')
def hide_listing(modeladmin, request, queryset):
    """Блокування оголошення за скаргою (з причиною, 4.5b): владелец получает причину, автор жалобы - итог."""
    reason, response = ask_reason(
        modeladmin, request, queryset, title='Приховування оголошення за скаргою',
        prompt='Вкажіть причину (її побачить власник оголошення)', required_error=BLOCK_REASON_REQUIRED,
    )
    if response is not None:
        return response
    listings, without_ad = {}, 0
    for report in queryset.select_related('listing'):
        if report.listing is None:
            without_ad += 1
        else:
            listings.setdefault(report.listing, []).append(report)  # one block and one notice per ad
    hidden = closed_only = changed = 0
    for listing, reports in listings.items():
        status = listing.status
        waiting = sum(report.status == Report.Status.NEW for report in reports)
        try:
            if status in BLOCKABLE_STATUSES or status == LocalListing.Status.BLOCKED:
                # 4.3a: blocked, not the owner's hidden. The service checks the right and closes the complaints.
                block_listing(
                    listing, request.user, f'Скарга report#{reports[0].pk}: {reason}',
                    BlockedSource.REPORT, request=request,
                )
                if status != LocalListing.Status.BLOCKED:
                    notify_listing_hidden(listing, reason)
                hidden += waiting
            else:
                close_listing_reports(listing, request.user, request)
                closed_only += waiting
        except PermissionDenied:
            modeladmin.message_user(request, 'Немає права блокувати оголошення.', messages.ERROR)
        except ValidationError:  # sold or deleted while the action was running
            changed += waiting
    if hidden:
        modeladmin.message_user(request, f'Оголошення сховано, скарги закриті: {hidden}.', messages.SUCCESS)
    if closed_only:
        modeladmin.message_user(
            request, f'Оголошення вже не в каталозі, тому не блокувалося; скарги закриті: {closed_only}.',
            messages.WARNING)
    if changed:
        modeladmin.message_user(
            request, f'Статус оголошення щойно змінився, повторіть дію. Скарги лишилися відкритими: {changed}.',
            messages.WARNING)
    if without_ad:
        modeladmin.message_user(
            request, f'Скарги не на оголошення лишилися відкритими: {without_ad}.', messages.WARNING)


@admin.action(permissions=['change'], description='Заблокувати користувача + закрити скаргу (з причиною)')
def ban_reported_user(modeladmin, request, queryset):
    """Блокування через users.services.block_user (UserBlock, журнал, сесії, оголошення → hidden)."""
    if not request.user.has_perm('local_listings.moderate_locallisting'):
        # block_user does not check rights itself, so the action does (4.5b)
        modeladmin.message_user(request, 'Немає права блокувати користувачів.', messages.ERROR)
        return None
    reason, response = ask_reason(
        modeladmin, request, queryset, title='Блокування користувача за скаргою',
        prompt='Вкажіть причину блокування', required_error=BLOCK_REASON_REQUIRED,
    )
    if response is not None:
        return response
    count = skipped = 0
    for report in queryset.select_related('reported_user', 'listing__owner'):
        target = report.reported_user or (report.listing.owner if report.listing else None)
        if not target:
            continue
        with transaction.atomic():
            try:
                block_user(target, request.user, reason, request=request)
            except ValidationError:
                skipped += 1  # співробітника або себе не блокуємо; скарга лишається відкритою
                continue
            close_report(report, request.user, Report.Status.REVIEWED, request=request)
        count += 1
    modeladmin.message_user(
        request, f'Заблоковано користувачів, скарги закриті: {count}. Пропущено: {skipped}.', messages.WARNING,
    )


@admin.action(permissions=['change'], description='Приховати відгук про майстра + закрити скаргу')
def hide_pro_review(modeladmin, request, queryset):
    if not request.user.has_perm('services.moderate_proprofile'):
        modeladmin.message_user(request, 'Немає права приховувати відгуки.', messages.ERROR)
        return
    count = 0
    for report in queryset.filter(pro_review__isnull=False).select_related('pro_review__request'):
        with transaction.atomic():
            review = report.pro_review
            review.is_published = False
            review.save(update_fields=['is_published'])  # the signal recalculates the rating
            close_report(report, request.user, Report.Status.REVIEWED, request=request)
        count += 1
    modeladmin.message_user(request, f'Відгуки приховано, скарги закриті: {count}.', messages.SUCCESS)


@admin.action(permissions=['change'], description='Відхилити скарги')
def dismiss_report(modeladmin, request, queryset):
    count = 0
    for report in queryset.exclude(status=Report.Status.DISMISSED):
        with transaction.atomic():
            close_report(report, request.user, Report.Status.DISMISSED, request=request)
        count += 1
    modeladmin.message_user(request, f'Скарги відхилено: {count}.', messages.INFO)


class AwaitingDecisionFilter(admin.SimpleListFilter):
    title = 'Рішення за скаргами'
    parameter_name = 'awaiting'

    def lookups(self, request, model_admin):
        return [('1', 'Чекають рішення через скарги')]

    def queryset(self, request, queryset):
        if self.value() != '1':
            return queryset
        # Returned to the queue, or left in the catalog although many people complain.
        waiting = Q(listing__status=LocalListing.Status.PENDING) | Q(
            listing__status=LocalListing.Status.ACTIVE, listing__autohide_deferred_at__isnull=False)
        return queryset.filter(waiting, status=Report.Status.NEW)


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ['id', 'reporter', 'listing', 'reported_user', 'pro_review', 'reason', 'status', 'autohide_state',
                    'created_at']
    list_filter = [AwaitingDecisionFilter, 'status', 'reason']
    search_fields = ['reporter__email', 'listing__make', 'reported_user__email']
    raw_id_fields = ['reporter', 'listing', 'reported_user', 'pro_review']
    readonly_fields = ['created_at']
    ordering = ['-created_at']
    actions = [hide_listing, ban_reported_user, hide_pro_review, dismiss_report]

    fieldsets = (
        ('Скарга', {
            'fields': ('reporter', 'listing', 'reported_user', 'pro_review', 'reason', 'comment', 'status'),
        }),
        ('Дата', {'fields': ('created_at',), 'classes': ('collapse',)}),
    )

    @admin.display(description='Автоприховування')
    def autohide_state(self, obj):
        if obj.listing is None or obj.listing.autohide_deferred_at is None:
            return '—'
        return 'Багато скарг, не приховано: вирішіть вручну'

    def get_readonly_fields(self, request, obj=None):
        # Only actions change status (audit + notifications); non-superusers cannot edit the form at all.
        if request.user.is_superuser:
            return self.readonly_fields
        return ['reporter', 'listing', 'reported_user', 'pro_review', 'reason', 'comment', 'status', 'created_at']

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('reporter', 'listing', 'reported_user', 'pro_review')
