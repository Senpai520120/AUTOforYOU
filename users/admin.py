from collections import Counter
from datetime import datetime, time, timedelta

from django import forms
from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.contrib.admin.utils import unquote
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from audit.models import AuditAction
from audit.services import log_action
from core.admin_actions import has_own_page
from local_listings.dealer_limits import DealerGrantError, end_plans, grant_plan, set_partner
from local_listings.models import DealerPlan
from reports.services import remove_reported_avatar
from telegram_bot.models import unlink_telegram

from .admin_holdings import MasterFilter, holdings_of
from .email_change import drop_email_changes
from .models import ConsentRecord, CustomUser, DealerApplication, TrustedShop, UserBlock
from .services import (
    BLOCK_REASON_REQUIRED,
    NO_EMAIL_RIGHTS,
    UNBLOCK_REASON_REQUIRED,
    AccountDeletionError,
    PrivilegedApplicantError,
    RoleGrantError,
    anonymize_user,
    approve_application,
    assign_role,
    block_or_prolong,
    block_until_text,
    change_block_term,
    keep_disabled_after_block,
    reject_application,
    revoke_all_sessions,
    revoke_role,
    unblock_user,
)
from .social import RemovalReason, disconnect_all

SUPPORT_EMAIL_CHANGE_NOTE = (
    'Email чужого акаунту змінено: пароль більше не діє, усі пристрої виведено, Telegram і вхід через SSO '
    'відв\'язано, підтвердження телефону скинуто, заплановане видалення скасовано. Повідомте користувачу, '
    'що новий пароль треба задати через «Забули пароль?».'
)


ACCOUNT_CHANGED = 'Акаунт змінився, поки сторінка була відкрита. Оновіть сторінку і внесіть зміни ще раз.'


EMAIL_REQUIRED_TO_STAY = 'Email не можна прибрати: без нього людина не зможе відновити доступ.'
NO_EMAIL_PASSWORD = (
    'Акаунт без email: пароль відключає вхід через Telegram, а увійти паролем нікуди. Спочатку додайте адресу.'  # noqa: S105 - a message to the operator
)
PRIVILEGE_FIELDS = ('is_superuser', 'is_staff', 'groups', 'user_permissions')


class AccountAddForm(AdminUserCreationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The model allows no address only for a Telegram sign-up.
        self.fields['email'].required = True


class AccountChangeForm(UserChangeForm):
    """Refuses a page opened before the account changed hands.

    The form posts every field back, so an old page would return the address of a thief to an account that
    its owner has got back meanwhile (9.15).
    """
    seen_state = forms.CharField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['seen_state'].initial = self._state_of(self.instance)

    @staticmethod
    def _state_of(user):
        return f'{user.session_version}:{user.email}'

    def clean(self):
        cleaned = super().clean()
        # The admin saves inside a transaction, so the row stays locked until the changes are written.
        stored = CustomUser.objects.select_for_update().get(pk=self.instance.pk)
        if cleaned.get('seen_state') != self._state_of(stored):
            raise ValidationError(ACCOUNT_CHANGED)
        # An address with its own error is not in `cleaned` at all.
        if 'email' in cleaned and not cleaned['email']:
            if stored.email:
                raise ValidationError(EMAIL_REQUIRED_TO_STAY)
            if any(cleaned.get(name) for name in PRIVILEGE_FIELDS):
                raise ValidationError(NO_EMAIL_RIGHTS)
        return cleaned


class ReasonForm(forms.Form):
    reason = forms.CharField(
        label='Причина', required=False, max_length=2000,
        widget=forms.Textarea(attrs={'rows': 3, 'cols': 60}),
    )


class BlockForm(ReasonForm):
    """A reason and a term (9.5): a number of days, the last blocked day, or for good."""
    term = forms.ChoiceField(
        label='Строк', required=False,
        choices=[('', 'Назавжди'), ('1', '1 день'), ('7', '7 днів'), ('30', '30 днів'), ('date', 'До дати')],
    )
    until = forms.DateField(
        label='Останній день блокування', required=False, widget=forms.DateInput(attrs={'type': 'date'}),
    )

    def clean(self):
        cleaned = super().clean()
        term, until = cleaned.get('term'), cleaned.get('until')
        cleaned['expires_at'] = None
        if term == 'date':
            if until is None or until < timezone.localdate():
                raise ValidationError('Вкажіть останній день блокування: сьогодні або пізніше.')
            end = datetime.combine(until + timedelta(days=1), time.min)
            cleaned['expires_at'] = timezone.make_aware(end)
        elif term:
            cleaned['expires_at'] = timezone.now() + timedelta(days=int(term))
        return cleaned


def ask_reason(modeladmin, request, queryset, *, title, prompt, required_error):
    """Intermediate page with the reason for an admin action (1.13).

    Returns (reason, None) when the reason is entered, otherwise (None, TemplateResponse with the form).
    An empty reason - the form again with an error; the action does nothing.
    """
    data, response = ask_form(
        modeladmin, request, queryset, ReasonForm, title=title, prompt=prompt, required_error=required_error)
    return data and data['reason'], response


def ask_form(modeladmin, request, queryset, form_class, *, title, prompt, required_error):
    """The same page for a form with a ``reason`` field and others: (cleaned_data, None) or (None, response)."""
    error = ''
    if 'apply' in request.POST:
        form = form_class(request.POST)
        if form.is_valid() and form.cleaned_data['reason']:
            return form.cleaned_data, None
        error = ' '.join(form.non_field_errors()) or required_error
    else:
        form = form_class()
    context = {
        **modeladmin.admin_site.each_context(request),
        'title': title,
        'prompt': prompt,
        'form': form,
        'error': error,
        'objects': list(queryset),
        'action': request.POST.get('action', ''),
        'opts': modeladmin.model._meta,
        'action_checkbox_name': helpers.ACTION_CHECKBOX_NAME,
    }
    return None, TemplateResponse(request, 'admin/action_reason.html', context)


def already_blocked_text(results) -> str:
    """What happened to the people who were blocked before this decision."""
    if not results['prolonged'] and not results['kept']:
        return ''
    return (f' Уже були заблоковані: строк продовжено: {results["prolonged"]}, '
            f'строк не змінено (чинний не коротший): {results["kept"]}.')


BLOCK_PROMPT = 'Вкажіть причину блокування. Її побачить користувач, тож не називайте, хто скаржився'


@has_own_page
@admin.action(permissions=['change'], description='Заблокувати вибраних користувачів (з причиною)')
def ban_users(modeladmin, request, queryset):
    data, response = ask_form(
        modeladmin, request, queryset, BlockForm, title='Блокування користувачів',
        prompt=BLOCK_PROMPT, required_error=BLOCK_REASON_REQUIRED,
    )
    if response is not None:
        return response
    results = Counter()
    for user in queryset:
        try:
            results[block_or_prolong(
                user, request.user, data['reason'], request=request, expires_at=data['expires_at'])] += 1
        except ValidationError:
            results['skipped'] += 1  # staff, superuser or oneself
    modeladmin.message_user(
        request,
        f'Заблоковано: {results["blocked"]}. Пропущено (співробітники або ви самі): {results["skipped"]}.'
        + already_blocked_text(results),
        messages.WARNING,
    )


@has_own_page
@admin.action(permissions=['change'], description='Змінити строк блокування (продовжити або скоротити)')
def change_ban_term(modeladmin, request, queryset):
    data, response = ask_form(
        modeladmin, request, queryset, BlockForm, title='Строк блокування',
        prompt=BLOCK_PROMPT, required_error=BLOCK_REASON_REQUIRED,
    )
    if response is not None:
        return response
    done = skipped = 0
    for user in queryset:
        try:
            changed = change_block_term(user, request.user, data['expires_at'], data['reason'], request=request)
        except ValidationError:
            changed = False
        done += changed
        skipped += not changed
    modeladmin.message_user(
        request, f'Строк змінено: {done}. Пропущено (не заблоковані або співробітники): {skipped}.', messages.WARNING,
    )


@admin.action(permissions=['change'], description='Не вмикати після блокування')
def keep_disabled(modeladmin, request, queryset):
    done = sum(keep_disabled_after_block(user, request.user, request=request) for user in queryset)
    modeladmin.message_user(
        request, f'Залишаться вимкненими після блокування: {done}. '
        f'Пропущено (не заблоковані або вже вимкнені): {len(queryset) - done}.', messages.WARNING,
    )


@has_own_page
@admin.action(permissions=['change'], description='Розблокувати вибраних користувачів (з причиною)')
def unban_users(modeladmin, request, queryset):
    reason, response = ask_reason(
        modeladmin, request, queryset, title='Розблокування користувачів',
        prompt='Вкажіть причину розблокування', required_error=UNBLOCK_REASON_REQUIRED,
    )
    if response is not None:
        return response
    count = sum(unblock_user(user, request.user, reason, request=request) for user in queryset)
    modeladmin.message_user(request, f'Розблоковано: {count}.', messages.SUCCESS)


def avatar_preview(user):
    """The profile photo as the moderator sees it, blocked accounts included."""
    if user is None or not user.avatar_thumbnail:
        return '—'
    return format_html('<img src="{}" alt="Фото профілю" width="96" height="96">', user.avatar_thumbnail.url)


def remove_photos_of(modeladmin, request, users, reason: str) -> None:
    """The moderator's removal, from the user list and from a complaint alike. The caller checks the right."""
    removed = [remove_reported_avatar(user, request.user, reason, request=request) for user in users]
    done, gone = sum(removed), len(removed) - sum(removed)
    text = f'Прибрано фото: {done}.'
    if gone:
        text += f' Фото вже не було: {gone} (скарги на фото, якщо були, закрито).'
    modeladmin.message_user(request, text, messages.SUCCESS if done else messages.WARNING)


class DeletedFilter(admin.SimpleListFilter):
    title = 'видалений'
    parameter_name = 'deleted'

    def lookups(self, request, model_admin):
        return (('yes', 'Видалений (знеособлено)'), ('scheduled', 'Видалення заплановано'), ('no', 'Ні'))

    def queryset(self, request, queryset):
        if self.value() == 'yes':
            return queryset.filter(deleted_at__isnull=False)
        if self.value() == 'scheduled':
            return queryset.filter(deletion_scheduled_at__isnull=False, deleted_at__isnull=True)
        if self.value() == 'no':
            return queryset.filter(deleted_at__isnull=True)
        return queryset


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    model = CustomUser
    form = AccountChangeForm
    add_form = AccountAddForm
    list_display = ('email', 'phone', 'role', 'is_verified_dealer', 'is_partner_dealer', 'is_banned', 'is_email_verified', 'is_staff', 'created_at')
    list_filter = ('role', 'is_verified_dealer', 'is_partner_dealer', 'is_banned', 'is_email_verified', 'is_staff', MasterFilter, DeletedFilter)
    search_fields = ('email', 'phone')
    ordering = ('-created_at',)
    actions = [
        ban_users, change_ban_term, keep_disabled, unban_users, 'remove_photos', 'assign_broker', 'revoke_broker', 'assign_moderator', 'revoke_moderator',
        'anonymize', 'reset_phone_verification', 'assign_partner', 'revoke_partner', 'end_dealer_plans',
    ]
    # role and is_verified_dealer change only via actions/the service, not via the form.
    # is_banned - only via actions/block_user (UserBlock, journal, session revocation, hiding of listings).
    readonly_fields = ('role', 'is_verified_dealer', 'is_partner_dealer', 'is_banned', 'block_history', 'deletion_scheduled_at', 'deleted_at',
                       'verified_phone', 'phone_verified_at', 'account_types', 'import_regions', 'photo', 'holdings')

    PRIVILEGE_FIELDS = PRIVILEGE_FIELDS
    ATTRIBUTION_FIELDS = ('first_touch_utm', 'first_touch_referrer', 'first_touch_entry_url')

    def _can_see_attribution(self, request):
        user = request.user
        # Only the right: access can be revoked even from the admin role (the «Адміністратори» group gets it in the
        # migration).
        return bool(user.is_active and user.has_perm('users.view_attribution'))

    def get_object(self, request, object_id, from_field=None):
        user = super().get_object(request, object_id, from_field)
        if user is not None:
            user.admin_request = request  # «holdings» shows only what this staff member may open
        return user

    @admin.display(description='Що є в користувача')
    def holdings(self, obj):
        return holdings_of(obj.admin_request, obj)

    def object_actions(self, request, obj):
        # The actions do not check the account one by one: a card that may not be edited offers none.
        if obj.deleted_at is not None or not self.has_change_permission(request, obj):
            return []
        superuser, admin_role = request.user.is_superuser, request.user.is_admin_role
        other = obj.pk != request.user.pk
        bannable = other and not obj.is_staff and not obj.is_superuser
        assignable = other and not obj.is_superuser
        roles = CustomUser.Role
        allowed = {
            'ban_users': bannable and not obj.is_banned,
            'change_ban_term': obj.is_banned,
            'keep_disabled': obj.is_banned,
            'unban_users': obj.is_banned,
            'remove_photos': bool(obj.avatar_thumbnail),
            'assign_broker': superuser and assignable and obj.role != roles.BROKER,
            'revoke_broker': superuser and obj.role == roles.BROKER,
            'assign_moderator': superuser and assignable and obj.role != roles.MODERATOR,
            'revoke_moderator': superuser and obj.role == roles.MODERATOR,
            'anonymize': superuser and other and not obj.is_superuser,
            'reset_phone_verification': obj.phone_verified_at is not None,
            'assign_partner': admin_role and assignable and obj.is_verified_dealer and not obj.is_partner_dealer,
            'revoke_partner': admin_role and obj.is_partner_dealer,
            'end_dealer_plans': admin_role and obj.dealer_subscriptions.filter(ends_at__gt=timezone.now()).exists(),
        }
        names = [name for name, fits in allowed.items() if fits]
        if obj.is_verified_dealer:
            names += [name for name in self.get_actions(request) if name.startswith('grant_dealer_plan_')]
        return names

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is not None:
            fieldsets = (*fieldsets, ('Що є в користувача', {'fields': ('holdings',)}))
        if obj is not None and self.has_change_permission(request, obj):
            fieldsets = (*fieldsets, (None, {'fields': ('seen_state',)}))
        if obj is not None and self._can_see_attribution(request):
            # Source of visit (2.14): read-only and admin only; a moderator and a broker do not see it.
            fieldsets = (*fieldsets, ('Джерело візиту', {'fields': self.ATTRIBUTION_FIELDS, 'classes': ('collapse',)}))
        return fieldsets

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            # D6 (1.17): only a superuser edits rights; otherwise staff with change_customuser would promote themselves.
            fields += [f for f in self.PRIVILEGE_FIELDS if f not in fields]
        if self._can_see_attribution(request):
            fields += [f for f in self.ATTRIBUTION_FIELDS if f not in fields]
        return fields

    def has_change_permission(self, request, obj=None):
        # Staff (and superuser) are edited only by a superuser: otherwise staff with change_customuser changes
        # their password/email and takes over the account. user_change_password checks this method.
        if obj is not None and obj.is_staff and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    @admin.display(description='Фото профілю')
    def photo(self, obj):
        return avatar_preview(obj)

    @has_own_page
    @admin.action(permissions=['change'], description='Прибрати фото профілю (з причиною)')
    def remove_photos(self, request, queryset):
        if not request.user.has_perm('local_listings.moderate_locallisting'):
            self.message_user(request, 'Немає права прибирати фото.', messages.ERROR)
            return None
        reason, response = ask_reason(
            self, request, queryset, title='Прибирання фото профілю',
            prompt='Вкажіть причину (її побачить користувач)', required_error='Вкажіть причину.')
        if response is not None:
            return response
        if not request.user.is_superuser:
            queryset = queryset.exclude(is_staff=True).exclude(is_superuser=True)
        remove_photos_of(self, request, queryset, reason)
        return None

    @admin.display(description='Історія блокувань')
    def block_history(self, obj):
        # Read-only (1.13): the reason is visible only to staff in the admin. Not inline - the formset would break the
        # form POST.
        blocks = list(UserBlock.objects.filter(user=obj).select_related('blocked_by', 'unblocked_by')) if obj else []
        if not blocks:
            return '—'
        return format_html_join(
            '', '<p>{} · {} · {} · «{}»{}</p>',
            (
                (
                    timezone.localtime(b.blocked_at).strftime('%Y-%m-%d %H:%M'),
                    b.blocked_by or 'система',
                    block_until_text(b.expires_at),
                    b.reason,
                    format_html(' — розблоковано {} ({}): «{}»',
                                timezone.localtime(b.unblocked_at).strftime('%Y-%m-%d %H:%M'),
                                b.unblocked_by or 'система', b.unblock_reason) if b.unblocked_at else '',
                )
                for b in blocks
            ),
        )

    def has_delete_permission(self, request, obj=None):
        # A cascade deletion would wipe the deals, correspondence and reviews of the other party (06-S11):
        # instead — the action «Анонімізувати» (the same service as the API).
        return False

    @has_own_page
    @admin.action(permissions=['change'], description='Анонімізувати (видалити акаунт)')
    def anonymize(self, request, queryset):
        if not request.user.is_superuser:
            self.message_user(request, 'Анонімізує лише суперкористувач.', messages.ERROR)
            return None
        queryset = queryset.exclude(pk=request.user.pk)
        reason, response = ask_reason(
            self, request, queryset, title='Анонімізація акаунтів',
            prompt='Дію не можна скасувати: особисті дані, оголошення та фото буде видалено. '
                   'Вкажіть причину без персональних даних',
            required_error='Причину анонімізації вказати обов\'язково.',
        )
        if response is not None:
            return response
        done = skipped = 0
        for user in queryset:
            try:
                with transaction.atomic():
                    if anonymize_user(user):
                        log_action(request.user, AuditAction.USER_ANONYMIZE, user, reason=reason, request=request)
                        done += 1
            except AccountDeletionError:
                skipped += 1
        self.message_user(request, f'Анонімізовано: {done}. Пропущено (суперкористувачі): {skipped}.', messages.WARNING)
        return None

    def _privileges(self, pk):
        """What the stored account holds of PRIVILEGE_FIELDS, to tell a grant from any other edit."""
        user = CustomUser.objects.get(pk=pk)
        held = set()
        for name in self.PRIVILEGE_FIELDS:
            if CustomUser._meta.get_field(name).many_to_many:
                held |= {(name, item) for item in getattr(user, name).values_list('pk', flat=True)}
            elif getattr(user, name):
                held.add((name, True))
        return held

    def save_related(self, request, form, formsets, change):
        # Groups and permissions are written here, after save_model.
        super().save_related(request, form, formsets, change)
        user = form.instance
        if change and self._privileges(user.pk) - request.privileges_before:
            # The bot opens moderation to a chat that asks for no password, as in the role actions.
            chat_unlinked = unlink_telegram(user.pk)
            user.refresh_from_db(fields=['telegram_id', 'verified_phone', 'phone_verified_at'])
            disconnect_all(user, reason=RemovalReason.NEW_RIGHTS, actor=request.user, request=request,
                           chat_unlinked=chat_unlinked)
            # Not for one's own account: it would throw the superuser out of the page being saved.
            if user.pk != request.user.pk:
                revoke_all_sessions(user)

    def user_change_password(self, request, id, form_url=''):
        # Django's view saves the password itself, so the row before and after tells whether one was set.
        with transaction.atomic():
            before = self.get_object(request, unquote(id))
            if before is not None and not before.email and self.has_change_permission(request, before):
                self.message_user(request, NO_EMAIL_PASSWORD, messages.ERROR)
                return HttpResponseRedirect(reverse('admin:users_customuser_change', args=[before.pk]))
            response = super().user_change_password(request, id, form_url)
            if before is not None:
                user = CustomUser.objects.get(pk=before.pk)
                if user.password != before.password and user.has_usable_password():
                    # The bot chat manages the ads and gets the messages, so it goes as with a reset by e-mail.
                    disconnect_all(
                        user, reason=RemovalReason.PASSWORD_BY_SUPPORT, actor=request.user, request=request,
                        chat_unlinked=unlink_telegram(user.pk),
                    )
        return response

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            if change:
                request.privileges_before = self._privileges(obj.pk)
            super().save_model(request, obj, form, change)
            if change and 'email' in form.changed_data:
                by_owner = obj.pk == request.user.pk
                drop_email_changes(obj, by_owner=by_owner)
                if not by_owner:
                    self.message_user(request, SUPPORT_EMAIL_CHANGE_NOTE, messages.WARNING)
            # Manual account disabling (is_active) also cuts all sessions (01-S12).
            elif change and 'is_active' in form.changed_data and not obj.is_active:
                revoke_all_sessions(obj)

    def _role_action(self, request, queryset, func, role, text, level):
        # Roles are assigned only by a superuser: view-only staff with someone else's actions permission does not get
        # them.
        if not request.user.is_superuser:
            self.message_user(request, 'Ролі призначає лише суперкористувач.', messages.ERROR)
            return
        n, refused = 0, []
        for user in queryset:
            try:
                n += func(user, role, request.user, request=request)
            except RoleGrantError as error:
                refused.append(f'№{user.pk}: {error}')
        self.message_user(request, f'{text}: {n}.', level)
        if refused:
            self.message_user(request, ' '.join(refused), messages.ERROR)

    @admin.action(permissions=['change'], description='Скинути підтвердження телефону')
    def reset_phone_verification(self, request, queryset):
        # 4.10: support frees the number (e.g. "the number is already confirmed on another account").
        if not request.user.is_superuser:
            queryset = queryset.exclude(is_staff=True).exclude(is_superuser=True)
        n = 0
        for user in queryset.exclude(phone_verified_at=None):
            with transaction.atomic():
                CustomUser.objects.filter(pk=user.pk).update(verified_phone=None, phone_verified_at=None)
                log_action(request.user, AuditAction.USER_PHONE_RESET, user, request=request)
            n += 1
        self.message_user(request, f'Підтвердження телефону скинуто: {n}.', messages.SUCCESS)

    def _refuse_non_admin(self, request) -> bool:
        if request.user.is_admin_role:
            return False
        self.message_user(request, 'Це може лише адміністратор.', messages.ERROR)
        return True

    def _dealer_action(self, request, queryset, func, done_text):
        """9.19: the partner mark and packages are given by the admin role only."""
        if self._refuse_non_admin(request):
            return
        done, refused = 0, []
        for user in queryset:
            try:
                done += bool(func(user))
            except DealerGrantError as error:
                refused.append(f'№{user.pk}: {error}')
        self.message_user(request, f'{done_text}: {done}.', messages.SUCCESS)
        if refused:
            self.message_user(request, ' '.join(refused), messages.ERROR)

    @admin.action(permissions=['change'], description='Позначити партнером AUTOforYOU')
    def assign_partner(self, request, queryset):
        self._dealer_action(request, queryset, lambda u: set_partner(u, True, request.user, request), 'Позначено партнерів')

    @admin.action(permissions=['change'], description='Зняти позначку партнера')
    def revoke_partner(self, request, queryset):
        self._dealer_action(request, queryset, lambda u: set_partner(u, False, request.user, request), 'Знято позначок')

    @has_own_page
    @admin.action(permissions=['change'], description='Завершити пакет дилера (з причиною)')
    def end_dealer_plans(self, request, queryset):
        if self._refuse_non_admin(request):
            return None
        reason, response = ask_reason(
            self, request, queryset, title='Завершення пакета дилера',
            prompt='Чинний і майбутні періоди закінчаться зараз, опубліковані оголошення залишаться. Вкажіть причину',
            required_error='Причину завершення пакета вказати обов\'язково.',
        )
        if response is None:
            self._dealer_action(
                request, queryset, lambda u: end_plans(u, request.user, reason, request), 'Завершено пакетів')
        return response

    def get_actions(self, request):
        actions = super().get_actions(request)
        if not (request.user.is_admin_role and self.has_change_permission(request)):
            return actions
        for plan in DealerPlan.objects.on_sale():  # one action per package on sale
            name = f'grant_dealer_plan_{plan.pk}'

            def grant(modeladmin, request, queryset, plan=plan):
                granted = []
                modeladmin._dealer_action(
                    request, queryset,
                    lambda u: granted.append(grant_plan(u, plan, request.user, request)) or True, 'Видано пакетів')
                if granted:  # a repeated grant prolongs the package: the admin sees what came out of it
                    dates = '; '.join(
                        f'№{row.user_id} - до {timezone.localtime(row.ends_at):%d.%m.%Y}' for row in granted)
                    modeladmin.message_user(request, f'Пакет діє: {dates}.', messages.INFO)

            actions[name] = (grant, name, f'Видати або продовжити: {plan}'.replace('%', '%%'))
        return actions

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Особисті дані', {'fields': ('photo', 'first_name', 'last_name', 'phone', 'verified_phone', 'phone_verified_at',
                                    'account_types', 'import_regions')}),
        ('Роль и статус', {'fields': ('role', 'is_verified_dealer', 'is_partner_dealer', 'is_banned', 'block_history', 'is_email_verified')}),
        ('Права', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Дати', {'fields': ('last_login', 'deletion_scheduled_at', 'deleted_at')}),
    )
    @admin.action(permissions=['change'], description='Призначити брокером')
    def assign_broker(self, request, queryset):
        self._role_action(request, queryset, assign_role, CustomUser.Role.BROKER, 'Призначено брокером', messages.SUCCESS)

    @admin.action(permissions=['change'], description='Зняти роль брокера')
    def revoke_broker(self, request, queryset):
        self._role_action(request, queryset, revoke_role, CustomUser.Role.BROKER, 'Знято роль брокера', messages.WARNING)

    @admin.action(permissions=['change'], description='Призначити модератором')
    def assign_moderator(self, request, queryset):
        self._role_action(request, queryset, assign_role, CustomUser.Role.MODERATOR, 'Призначено модератором', messages.SUCCESS)

    @admin.action(permissions=['change'], description='Зняти роль модератора')
    def revoke_moderator(self, request, queryset):
        self._role_action(request, queryset, revoke_role, CustomUser.Role.MODERATOR, 'Знято роль модератора', messages.WARNING)

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'password1', 'password2'),
        }),
    )


@admin.register(TrustedShop)
class TrustedShopAdmin(admin.ModelAdmin):
    list_display = ('name', 'type', 'rating', 'owner', 'created_at')
    list_filter = ('type', 'rating')
    search_fields = ('name', 'owner__email')
    raw_id_fields = ('owner',)


@admin.action(permissions=['change'], description='Схвалити вибрані заявки')
def _approve(modeladmin, request, queryset):
    pending = queryset.filter(status=DealerApplication.Status.PENDING)
    count, refused = 0, []
    for app in pending:
        try:
            count += approve_application(app, request.user)
        except PrivilegedApplicantError as error:
            refused.append(str(error))
    modeladmin.message_user(request, f'Схвалено заявок: {count}.', messages.SUCCESS)
    if refused:
        modeladmin.message_user(request, ' '.join(refused), messages.ERROR)


@has_own_page
@admin.action(permissions=['change'], description='Відхилити вибрані заявки (з причиною)')
def _reject(modeladmin, request, queryset):
    pending = queryset.filter(status=DealerApplication.Status.PENDING)
    if not pending.exists():
        modeladmin.message_user(request, 'Серед вибраних немає заявок на розгляді.', messages.WARNING)
        return None
    reason, response = ask_reason(
        modeladmin, request, pending, title='Відхилення заявок дилера',
        prompt='Вкажіть причину (її побачить заявник)', required_error='Вкажіть причину відмови.')
    if response is not None:
        return response
    count = sum(reject_application(app, request.user, reason) for app in pending)
    modeladmin.message_user(request, f'Відхилено заявок: {count}.', messages.WARNING)
    return None


@admin.register(DealerApplication)
class DealerApplicationAdmin(admin.ModelAdmin):
    list_display = ('user', 'company_name', 'status', 'reviewed_by', 'created_at', 'reviewed_at')
    list_filter = ('status',)
    list_select_related = ('user', 'reviewed_by')  # reviewed_by is nullable, skipped by the default
    search_fields = ('user__email', 'company_name', 'full_name')
    raw_id_fields = ('user', 'reviewed_by')
    # status changes only through actions via the service: an edit in the form would bypass
    # approve_application (is_verified_dealer, role, email) - 01-Q2.
    # review_notes: the applicant reads it, so it is written only together with a rejection.
    readonly_fields = ('status', 'review_notes', 'agreed_to_processing_at', 'created_at', 'reviewed_at', 'reviewed_by')
    actions = [_approve, _reject]

    def object_actions(self, request, obj):
        return ['_approve', '_reject'] if obj.status == DealerApplication.Status.PENDING else []

    fieldsets = (
        (None, {'fields': (
            'user', 'company_name', 'full_name', 'contact_phone', 'documents',
            'agreed_to_processing_at',
        )}),
        ('Розгляд', {'fields': ('status', 'reviewed_by', 'review_notes', 'created_at', 'reviewed_at')}),
    )


# --- Entering the admin: the same counter per account as on the API (01-S16) ---

from django import forms  # noqa: E402
from django.contrib.admin.forms import AdminAuthenticationForm  # noqa: E402
from rest_framework.throttling import BaseThrottle  # noqa: E402

from . import lockout  # noqa: E402


class LockoutAdminAuthenticationForm(AdminAuthenticationForm):
    def clean(self):
        # cleaned_data: UsernameField has already brought the address to NFKC, as in the password check.
        email = (self.cleaned_data.get('username') or '').strip()
        if email:
            retry_after = lockout.is_locked(email)
            if not retry_after:
                _, retry_after = lockout.reserve_attempt(email, BaseThrottle().get_ident(self.request))
            if retry_after:
                minutes = max(1, -(-retry_after // 60))
                raise forms.ValidationError(
                    f'Забагато спроб входу. Спробуйте через {minutes} хв.', code='locked',
                )
        cleaned = super().clean()
        if email:
            lockout.reset(email)
        return cleaned


admin.site.login_form = LockoutAdminAuthenticationForm


@admin.register(ConsentRecord)
class ConsentRecordAdmin(admin.ModelAdmin):
    """Consent journal: read only, admin/superuser only (Q10). Moderator and broker do not see it."""
    list_display = ('given_at', 'document', 'doc_version', 'method', 'user', 'lead', 'partner_name')
    list_filter = ('document', 'doc_version', 'method', 'given_at')
    search_fields = ('user__email',)
    date_hierarchy = 'given_at'
    list_select_related = ('user', 'lead')
    actions = None

    def _is_admin(self, request):
        return bool(request.user.is_active and request.user.is_admin_role)

    def has_module_permission(self, request):
        return self._is_admin(request)

    def has_view_permission(self, request, obj=None):
        return self._is_admin(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
