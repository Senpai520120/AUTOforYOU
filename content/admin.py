from django.contrib import admin

from .models import Article, BlogPost, FaqItem, ImportCase, ImportStep, ServicePrice


class AdminOnlyMixin:
    """Тільки superuser або role=admin; модератор і брокер доступу не мають."""

    def _allowed(self, request):
        u = request.user
        return bool(u.is_active and u.is_staff and (u.is_superuser or getattr(u, 'is_admin_role', False)))

    def has_module_permission(self, request):
        return self._allowed(request)

    def has_view_permission(self, request, obj=None):
        return self._allowed(request)

    def has_add_permission(self, request):
        return self._allowed(request)

    def has_change_permission(self, request, obj=None):
        return self._allowed(request)

    def has_delete_permission(self, request, obj=None):
        return self._allowed(request)


@admin.register(ImportStep)
class ImportStepAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ('title', 'duration', 'order', 'is_active')
    list_editable = ('order', 'is_active')
    search_fields = ('title', 'description', 'duration')


@admin.register(FaqItem)
class FaqItemAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ('question', 'order', 'is_active', 'show_on_calculator')
    list_editable = ('order', 'is_active', 'show_on_calculator')
    search_fields = ('question', 'answer')


@admin.register(Article)
class ArticleAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ('title', 'slug', 'is_published', 'updated_at')


@admin.register(BlogPost)
class BlogPostAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ('title', 'slug', 'published_at', 'is_published')
    list_filter = ('is_published',)
    search_fields = ('title', 'summary', 'body')
    prepopulated_fields = {'slug': ('title',)}


@admin.register(ServicePrice)
class ServicePriceAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ('service', 'price', 'currency', 'payment_stage', 'order', 'is_active')
    list_editable = ('order', 'is_active')
    search_fields = ('service', 'payment_stage', 'refund_condition')


@admin.register(ImportCase)
class ImportCaseAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ('title', 'planned_usd', 'actual_usd', 'difference', 'consent_date', 'order', 'is_active')
    list_editable = ('order', 'is_active')
    search_fields = ('title', 'comment', 'consent_reference')
    fieldsets = (
        (None, {
            'description': 'Увага: кейс бачать усі. Не вказуйте ім\'я клієнта, VIN, держномер, телефон чи email '
                           '(імена система не розпізнає). Публікація лише після згоди клієнта.',
            'fields': ('title', 'comment', 'planned_usd', 'actual_usd')}),
        ('Згода клієнта', {'fields': ('consent_date', 'consent_reference')}),
        ('Публікація', {'fields': ('order', 'is_active')}),
    )

    @admin.display(description='Різниця, $')
    def difference(self, obj):
        return obj.difference_usd
