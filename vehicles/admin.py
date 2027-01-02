from django.contrib import admin
from django.template.response import TemplateResponse

from .catalog import merge_makes
from .models import (
    Vehicle,
    VehicleImage,
    VehicleMake,
    VehicleMakeAlias,
    VehicleModel,
    VehicleModelAlias,
)


class VehicleImageInline(admin.TabularInline):
    model = VehicleImage
    extra = 2
    fields = ('image', 'is_primary')


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ('make', 'model', 'year', 'vin', 'fuel_type', 'engine_cc', 'source_auction')
    list_filter = ('fuel_type', 'source_auction', 'year')
    search_fields = ('vin', 'make', 'model', 'lot_number')
    inlines = [VehicleImageInline]


class VehicleModelInline(admin.TabularInline):
    model = VehicleModel
    extra = 1
    fields = ('name', 'is_active')


class VehicleMakeAliasInline(admin.TabularInline):
    model = VehicleMakeAlias
    extra = 1


class VehicleModelAliasInline(admin.TabularInline):
    model = VehicleModelAlias
    extra = 1


@admin.register(VehicleMake)
class VehicleMakeAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active', 'sort_order')
    list_editable = ('is_active', 'sort_order')
    list_filter = ('is_active',)
    search_fields = ('name', 'search_key', 'aliases__alias')
    fields = ('name', 'slug', 'is_active', 'sort_order')
    inlines = [VehicleMakeAliasInline, VehicleModelInline]
    actions = ['merge']

    def object_actions(self, request, obj):
        return []  # merging needs several makes, chosen in the list

    @admin.action(description="Об'єднати марки", permissions=['change'])
    def merge(self, request, queryset):
        makes = list(queryset)
        if len(makes) < 2:
            self.message_user(request, 'Оберіть щонайменше дві марки.', level='warning')
            return None
        target = next((m for m in makes if str(m.pk) == request.POST.get('target')), None)
        if target is None:
            return TemplateResponse(request, 'admin/vehicles/merge_makes.html', {
                **self.admin_site.each_context(request), 'title': "Об'єднати марки", 'makes': makes,
                'opts': self.model._meta,
            })
        merge_makes(target, makes)
        self.message_user(request, f'Марки об\'єднано в «{target.name}».')
        return None


@admin.register(VehicleModel)
class VehicleModelAdmin(admin.ModelAdmin):
    list_display = ('name', 'make', 'is_active')
    list_filter = ('is_active',)
    list_select_related = ('make',)
    search_fields = ('name', 'make__name', 'aliases__alias')
    autocomplete_fields = ('make',)
    fields = ('make', 'name', 'slug', 'is_active')
    inlines = [VehicleModelAliasInline]
