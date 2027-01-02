import base64
import logging
from collections import Counter
from functools import wraps

from django.conf import settings
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from audit.models import AuditAction
from audit.services import log_action
from core.admin_actions import has_own_page
from core.admin_filters import PersonFilter
from local_listings.models import BlockedSource, LocalListing
from local_listings.moderation_notify import notify_listing_hidden
from local_listings.services import BLOCKABLE_STATUSES, block_listing
from services import feed
from services.models import OpenRequest
from users.admin import (
    BLOCK_PROMPT,
    BlockForm,
    already_blocked_text,
    ask_form,
    ask_reason,
    avatar_preview,
    remove_photos_of,
)
from users.services import BLOCK_REASON_REQUIRED, block_or_prolong

from .models import Report, against_q, involving_q
from .services import (
    close_listing_reports,
    close_open_request_reports,
    close_report,
    close_user_reports,
    warn_user,
)

logger = logging.getLogger(__name__)

# How many messages of a reported dialog one page shows; each opened page is written to the audit log.
DIALOGUE_PAGE_SIZE = 30


def can_read_reported_dialogue(user) -> bool:
    """Moderators (the group's permissions), not every staff account."""
    return user.has_perm('local_listings.moderate_locallisting') and user.has_perm('reports.view_report')


def not_about_oneself(action):
    """Nobody decides a complaint against themselves, a superuser included."""
    @wraps(action)
    def guarded(modeladmin, request, queryset):
        allowed = queryset.exclude(against_q(request.user))
        refused = queryset.count() - allowed.count()
        if refused:
            modeladmin.message_user(
                request, f'Скарги на вас самих вирішує інший модератор: {refused}.', messages.ERROR)
            if not allowed.exists():
                return None
        return action(modeladmin, request, allowed)

    return guarded


@has_own_page
@admin.action(permissions=['change'], description='Сховати оголошення + закрити скаргу')
@not_about_oneself
def hide_listing(modeladmin, request, queryset):
    """Blocking an ad following a complaint (with a reason, 4.5b): the owner gets the reason,
the complaint's author gets the outcome."""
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


@has_own_page
@admin.action(permissions=['change'], description='Заблокувати користувача + закрити скаргу (з причиною)')
@not_about_oneself
def ban_reported_user(modeladmin, request, queryset):
    """Blocking via users.services.block_user (UserBlock, journal, sessions, ads → hidden)."""
    if not request.user.has_perm('local_listings.moderate_locallisting'):
        # block_user does not check rights itself, so the action does (4.5b)
        modeladmin.message_user(request, 'Немає права блокувати користувачів.', messages.ERROR)
        return None
    data, response = ask_form(
        modeladmin, request, queryset, BlockForm, title='Блокування користувача за скаргою',
        prompt=BLOCK_PROMPT, required_error=BLOCK_REASON_REQUIRED,
    )
    if response is not None:
        return response
    results = Counter()
    decided = set()  # several complaints about one person are one decision about them
    for report in queryset.select_related(
            'reported_user', 'listing__owner', 'open_request__author', 'pro_review__request__author'):
        target = report.reported_user or (report.listing.owner if report.listing else None)
        if target is None and report.open_request is not None:
            target = report.open_request.author
        if target is None and report.pro_review is not None:
            target = report.pro_review.request.author
        if not target:
            continue
        with transaction.atomic():
            outcome = None
            if target.pk not in decided:
                try:
                    outcome = block_or_prolong(
                        target, request.user, data['reason'], request=request, expires_at=data['expires_at'])
                except ValidationError:
                    results['skipped'] += 1  # we do not block an employee or ourselves; the complaint stays open
                    continue
            close_user_reports(target, request.user, Report.Decision.BLOCKED, request=request)
            # A complaint about the ad: a no-op when blocking the ads has answered it already.
            close_report(
                report, request.user, Report.Status.REVIEWED, request=request, decision=Report.Decision.BLOCKED)
        decided.add(target.pk)
        if outcome:
            results[outcome] += 1
    modeladmin.message_user(
        request,
        f'Заблоковано користувачів, скарги закриті: {results["blocked"]}. Пропущено: {results["skipped"]}.'
        + already_blocked_text(results),
        messages.WARNING,
    )


@has_own_page
@admin.action(permissions=['change'], description='Попередити користувача + закрити всі скарги на нього (з причиною)')
@not_about_oneself
def warn_reported_user(modeladmin, request, queryset):
    if not request.user.has_perm('local_listings.moderate_locallisting'):
        modeladmin.message_user(request, 'Немає права попереджати користувачів.', messages.ERROR)
        return None
    reason, response = ask_reason(
        modeladmin, request, queryset, title='Попередження користувача за скаргою',
        prompt='За що попередження? Текст побачить користувач, тож не називайте, хто скаржився',
        required_error='Вкажіть причину попередження.',
    )
    if response is not None:
        return response
    targets = {
        report.reported_user
        for report in queryset.filter(reported_user__isnull=False, status=Report.Status.NEW)
        .select_related('reported_user')
    }
    warned = closed = 0
    for target in targets:
        if target.is_staff or target.is_superuser:
            continue
        count = warn_user(target, request.user, reason, request=request)
        warned += bool(count)
        closed += count
    modeladmin.message_user(
        request, f'Попереджено користувачів: {warned}, закрито скарг: {closed}. '
        'Скарги на оголошення та на співробітників не змінюються.',
        messages.SUCCESS if warned else messages.WARNING,
    )


@has_own_page
@admin.action(permissions=['change'], description='Прибрати фото профілю користувача (з причиною)')
@not_about_oneself
def remove_reported_photo(modeladmin, request, queryset):
    if not request.user.has_perm('local_listings.moderate_locallisting'):
        modeladmin.message_user(request, 'Немає права прибирати фото.', messages.ERROR)
        return None
    reason, response = ask_reason(
        modeladmin, request, queryset, title='Прибирання фото профілю за скаргою',
        prompt='Вкажіть причину. Її побачить користувач, тож не називайте, хто скаржився',
        required_error='Вкажіть причину.',
    )
    if response is not None:
        return response
    targets = {
        report.reported_user
        for report in queryset.filter(reported_user__isnull=False).select_related('reported_user')
    }
    remove_photos_of(
        modeladmin, request,
        [target for target in targets if not (target.is_staff or target.is_superuser)], reason)
    return None


@admin.action(permissions=['change'], description='Приховати відгук про майстра + закрити скаргу')
@not_about_oneself
def hide_pro_review(modeladmin, request, queryset):
    if not request.user.has_perm('services.moderate_proprofile'):
        modeladmin.message_user(request, 'Немає права приховувати відгуки.', messages.ERROR)
        return
    count = 0
    for report in queryset.filter(pro_review__isnull=False).select_related('pro_review__request'):
        with transaction.atomic():
            if not close_report(report, request.user, Report.Status.REVIEWED, request=request, action_taken=True):
                continue
            review = report.pro_review
            review.is_published = False
            review.save(update_fields=['is_published'])  # the signal recalculates the rating
        count += 1
    modeladmin.message_user(request, f'Відгуки приховано, скарги закриті: {count}.', messages.SUCCESS)


@has_own_page
@admin.action(permissions=['change'], description='Приховати заявку зі стрічки + закрити скаргу (з причиною)')
@not_about_oneself
def hide_reported_open_request(modeladmin, request, queryset):
    if not request.user.has_perm('services.moderate_proprofile'):
        modeladmin.message_user(request, 'Немає права приховувати заявки.', messages.ERROR)
        return None
    reason, response = ask_reason(
        modeladmin, request, queryset, title='Приховування заявки за скаргою', prompt='Вкажіть причину',
        required_error='Вкажіть причину.',
    )
    if response is not None:
        return response
    count = 0
    requests = OpenRequest.objects.filter(pk__in=queryset.values('open_request_id'))
    for open_request in requests:
        with transaction.atomic():
            feed.hide(open_request.pk, request.user, reason, http_request=request)
            count += close_open_request_reports(open_request, request.user, request=request)
    modeladmin.message_user(request, f'Заявки приховано, закрито скарг: {count}.', messages.SUCCESS)
    return None


@admin.action(permissions=['change'], description='Відхилити скарги')
@not_about_oneself
def dismiss_report(modeladmin, request, queryset):
    count = 0
    for report in queryset:
        count += close_report(
            report, request.user, Report.Status.DISMISSED, request=request, decision=Report.Decision.REJECTED)
    modeladmin.message_user(request, f'Скарги відхилено: {count}.', messages.INFO)


def _data_uri(file) -> str | None:
    """None when the file cannot be read: one lost photo must not hide the rest of the dialog."""
    try:
        with file.open('rb') as stored:
            return f'data:image/jpeg;base64,{base64.b64encode(stored.read()).decode()}'
    except Exception:  # every storage has its own errors
        logger.warning('message photo of a reported dialog is unreadable: %s', file.name, exc_info=True)
        return None


def _is_against(report, user) -> bool:
    return report is not None and Report.objects.filter(against_q(user), pk=report.pk).exists()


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


class AgainstFilter(PersonFilter):
    title = 'Скарги на користувача'
    parameter_name = 'against'

    def person_q(self, pk):
        return against_q(pk)


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ['id', 'reporter', 'listing', 'reported_user', 'pro_review', 'open_request', 'reason', 'status',
                    'decision', 'autohide_state', 'user_attention', 'dialogue_link', 'created_at']
    list_filter = [AwaitingDecisionFilter, AgainstFilter, 'status', 'reason']
    search_fields = ['reporter__email', 'listing__make', 'reported_user__email']
    raw_id_fields = ['reporter', 'listing', 'reported_user', 'pro_review', 'open_request', 'conversation']
    readonly_fields = ['created_at', 'reported_photo']
    ordering = ['-created_at']
    actions = [
        hide_listing, warn_reported_user, ban_reported_user, remove_reported_photo, hide_pro_review,
        hide_reported_open_request, dismiss_report,
    ]

    fieldsets = (
        ('Скарга', {
            'fields': (
                'reporter', 'listing', 'reported_user', 'reported_photo', 'pro_review', 'open_request',
                'conversation', 'reason', 'comment', 'status', 'decision',
            ),
        }),
        ('Дата', {'fields': ('created_at',), 'classes': ('collapse',)}),
    )

    def object_actions(self, request, obj):
        if obj.status != Report.Status.NEW:
            return []
        about_user = obj.reported_user is not None
        allowed = {
            'hide_listing': obj.listing is not None,
            'warn_reported_user': about_user,
            'ban_reported_user': True,  # the owner of the ad, the author of the review or request, or the person
            'remove_reported_photo': about_user and bool(obj.reported_user.avatar_thumbnail),
            'hide_pro_review': obj.pro_review is not None and obj.pro_review.is_published,
            'hide_reported_open_request': obj.open_request is not None and obj.open_request.hidden_at is None,
            'dismiss_report': True,
        }
        return [name for name, fits in allowed.items() if fits]

    @admin.display(description='Фото профілю')
    def reported_photo(self, obj):
        return avatar_preview(obj.reported_user)

    @admin.display(description='Автоприховування')
    def autohide_state(self, obj):
        if obj.listing is None or obj.listing.autohide_deferred_at is None:
            return '—'
        return 'Багато скарг, не приховано: вирішіть вручну'

    def get_readonly_fields(self, request, obj=None):
        # Only actions change status (audit + notifications); non-superusers cannot edit the form at all.
        if request.user.is_superuser:
            return self.readonly_fields
        return [
            'reporter', 'listing', 'reported_user', 'pro_review', 'open_request', 'conversation', 'reason',
            'comment', 'status', 'decision', 'created_at', 'reported_photo',
        ]

    def save_model(self, request, obj, form, change):
        if {'status', 'decision'} & set(form.changed_data):
            obj.action_taken = None  # recorded for the earlier answer, not for the one typed in by hand
        super().save_model(request, obj, form, change)

    def get_queryset(self, request):
        people = (
            Report.objects.filter(reported_user=OuterRef('reported_user'), status=Report.Status.NEW)
            .order_by().values('reported_user').annotate(n=Count('reporter', distinct=True)).values('n')
        )
        reports = (
            super().get_queryset(request)
            .select_related('reporter', 'listing', 'reported_user', 'pro_review', 'open_request')
            .annotate(open_complainants=Subquery(people, output_field=IntegerField()))
        )
        # A moderator with a side in a complaint does not see it anywhere: list, form, actions and dialog.
        return reports if request.user.is_superuser else reports.exclude(involving_q(request.user))

    def has_change_permission(self, request, obj=None):
        return not _is_against(obj, request.user) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return not _is_against(obj, request.user) and super().has_delete_permission(request, obj)

    @admin.display(description='Увага')
    def user_attention(self, obj):
        """A mark only: many complaints may come from competitors, so a person decides."""
        people = obj.open_complainants or 0
        if obj.status != Report.Status.NEW or people < settings.USER_REPORT_ATTENTION_THRESHOLD:
            return '—'
        return f'Скаржаться різні люди: {people}'

    @admin.display(description='Листування')
    def dialogue_link(self, obj):
        if obj.conversation_id is None or obj.status != Report.Status.NEW:
            return '—'
        return format_html('<a href="{}">Переглянути</a>', reverse('admin:reports_report_dialogue', args=[obj.pk]))

    def get_urls(self):
        own = [path('<int:pk>/dialogue/', self.admin_site.admin_view(self.dialogue_view), name='reports_report_dialogue')]
        return own + super().get_urls()

    def dialogue_view(self, request, pk):
        """9.26: the only way a moderator reads private messages: one dialog, while its complaint is open."""
        if not can_read_reported_dialogue(request.user):
            raise PermissionDenied
        report = get_object_or_404(
            self.get_queryset(request), pk=pk, status=Report.Status.NEW, conversation__isnull=False)
        messages_qs = (
            report.conversation.messages.filter(pk__lte=report.dialogue_last_message_id or 0)
            .prefetch_related('images').order_by('-pk')
        )
        page = Paginator(messages_qs, DIALOGUE_PAGE_SIZE).get_page(request.GET.get('p'))
        rows = [
            {
                'message': message,
                'author': 'Скаржник' if message.sender_id == report.reporter_id
                else 'Той, на кого скарга' if message.sender_id == report.reported_user_id else 'Інший учасник',
                # Inline, so no other address serves these files and every view of them is in the log.
                'photos': [_data_uri(image.thumbnail) for image in message.images.all()],
            }
            for message in reversed(page.object_list)
        ]
        log_action(
            request.user, AuditAction.REPORT_DIALOGUE_VIEW, report, request=request,
            after={'conversation': report.conversation_id, 'page': page.number},
        )
        return TemplateResponse(request, 'admin/reports/report/dialogue.html', {
            **self.admin_site.each_context(request),
            'title': f'Листування за скаргою #{report.pk}',
            'opts': self.model._meta, 'report': report, 'rows': rows, 'page': page,
        })
