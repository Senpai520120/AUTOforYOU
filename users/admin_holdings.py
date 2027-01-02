"""The user card: what the account has on the site, with links to the filtered admin lists."""
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from deals.models import Deal
from leads.models import Lead
from local_listings.models import LocalListing
from reports.models import Report, against_q
from services.models import OpenRequest, ProProfile, ProStatus, ServiceRequest

from .models import DealerApplication

# (label, model, query string of the list, rows of the account)
_LISTS = (
    ('Оголошення', LocalListing, 'owner__id__exact', lambda pk: {'owner': pk}),
    ('Заявки дилера', DealerApplication, 'user__id__exact', lambda pk: {'user': pk}),
    ('Заявки на пригін', Lead, 'user__id__exact', lambda pk: {'user': pk}),
    ('Скарги на нього', Report, 'against', against_q),
    ('Скарги від нього', Report, 'reporter__id__exact', lambda pk: {'reporter': pk}),
    ('Заявки до майстрів', ServiceRequest, 'author__id__exact', lambda pk: {'author': pk}),
    ('Заявки в стрічці', OpenRequest, 'author__id__exact', lambda pk: {'author': pk}),
    ('Угоди', Deal, 'person', None),
)


def holdings_of(request, user):
    """Only the lists this staff member may view; the counts are of the rows the list will show."""
    rows = []
    for label, model, parameter, rows_of in _LISTS:
        model_admin = admin.site.get_model_admin(model)
        if not model_admin.has_view_or_change_permission(request):
            continue
        queryset = model_admin.get_queryset(request)
        if model is Deal:
            count = (queryset.filter(seller=user) | queryset.filter(buyer=user)).count()
        else:
            condition = rows_of(user.pk)
            count = (queryset.filter(**condition) if isinstance(condition, dict)
                     else queryset.filter(condition)).count()
        url = f'{reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist")}?{parameter}={user.pk}'
        rows.append((label, format_html('<a href="{}">{}</a>', url, count) if count else 0))
    if admin.site.get_model_admin(ProProfile).has_view_or_change_permission(request):
        rows.insert(1, ('Анкета майстра', _master(user)))
    return format_html_join('', '<p>{}: {}</p>', rows) or '—'


def _master(user):
    profile = ProProfile.objects.filter(user=user).prefetch_related('services__category').first()
    if profile is None:
        return 'немає'
    specialities = ', '.join(service.category.name for service in profile.services.all()) or 'без спеціальності'
    return format_html('<a href="{}">{}</a> — {}', reverse('admin:services_proprofile_change', args=[profile.pk]),
                       specialities, profile.get_status_display())


class MasterFilter(admin.SimpleListFilter):
    title = 'Майстер'
    parameter_name = 'master'

    def lookups(self, request, model_admin):
        # No choices - Django drops the filter, and a typed ?master= narrows nothing.
        if not admin.site.get_model_admin(ProProfile).has_view_or_change_permission(request):
            return []
        return [('any', 'Є анкета'), ('moderation', 'Анкета на модерації'), ('published', 'Анкета опублікована')]

    def queryset(self, request, queryset):
        if self.value() == 'any':
            return queryset.filter(pro_profile__isnull=False)
        if self.value() in (ProStatus.MODERATION, ProStatus.PUBLISHED):
            return queryset.filter(pro_profile__status=self.value())
        return queryset
