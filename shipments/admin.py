import posixpath

from django import forms
from django.contrib import admin
from django.utils.html import format_html

from .models import Shipment, TrackingEvent
from .services import apply_event_status


class _ProtectedPhotoLink:
    """The value for the ClearableFileInput template: a link to the protected URL instead of storage.url."""

    def __init__(self, fieldfile):
        self.url = fieldfile.instance.get_photo_url()
        self._label = posixpath.basename(fieldfile.name)

    def __str__(self):
        return self._label


class ProtectedPhotoInput(forms.ClearableFileInput):
    # Tracking photos are in private storage: the link leads to /api/v1/shipments/…/photo/.
    def format_value(self, value):
        if self.is_initial(value) and getattr(value, 'instance', None) is not None:
            return _ProtectedPhotoLink(value)
        return super().format_value(value)


class TrackingEventForm(forms.ModelForm):
    class Meta:
        model = TrackingEvent
        fields = '__all__'
        widgets = {'photo': ProtectedPhotoInput}
        help_texts = dict.fromkeys(
            ('note', 'photo'), 'Бачать усі спостерігачі контейнера: не вказуйте даних окремого клієнта.')


class ShipmentForm(forms.ModelForm):
    class Meta:
        model = Shipment
        fields = '__all__'

    def clean_status(self):
        status = self.cleaned_data['status']
        # self.instance still holds the stored status: it is filled from the form after the fields are cleaned.
        current = self.instance.status
        if self.instance.pk and status != current and not self.instance.can_transition_to(status):
            allowed = ', '.join(str(s.label) for s in Shipment.VALID_TRANSITIONS[current]) or 'немає'
            raise forms.ValidationError(
                f'Не можна змінити статус «{self.instance.get_status_display()}» на «{Shipment.Status(status).label}». '
                f'Доступний наступний крок: {allowed}.')
        return status


class TrackingEventInline(admin.TabularInline):
    model = TrackingEvent
    form = TrackingEventForm
    extra = 1
    fields = ('status', 'note', 'photo', 'created_at')
    readonly_fields = ('created_at',)


@admin.register(Shipment)
class ShipmentAdmin(admin.ModelAdmin):
    form = ShipmentForm
    list_display = ('container_no', 'vessel', 'status', 'arrival_port_eu', 'eta', 'vehicle_count')
    list_filter = ('status', 'arrival_port_eu')
    search_fields = ('container_no', 'vessel')
    raw_id_fields = ('vehicles', 'watchers')  # a list of all the accounts would not open
    inlines = [TrackingEventInline]

    def vehicle_count(self, obj):
        return obj.vehicles.count()
    vehicle_count.short_description = 'Авто'

    def save_model(self, request, obj, form, change):
        obj.status_before = Shipment.objects.filter(pk=obj.pk).values_list('status', flat=True).first()
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        # Read before the inline events move the status further.
        shipment, new_status = form.instance, form.instance.status
        super().save_related(request, form, formsets, change)
        old_status = shipment.status_before
        added = [event.status for formset in formsets for event in getattr(formset, 'new_objects', [])]
        if change and old_status != new_status and new_status not in added:
            TrackingEvent.objects.create(
                shipment=shipment, status=new_status,
                note=f'Статус змінено в адмінці ({old_status} → {new_status})'
            )

    def save_formset(self, request, form, formset, change):
        super().save_formset(request, form, formset, change)
        for event in formset.new_objects:
            apply_event_status(event)


@admin.register(TrackingEvent)
class TrackingEventAdmin(admin.ModelAdmin):
    form = TrackingEventForm
    list_display = ('shipment', 'status', 'note_short', 'photo_thumb', 'created_at')
    list_filter = ('status',)
    date_hierarchy = 'created_at'

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            apply_event_status(obj)

    def note_short(self, obj):
        return obj.note[:60] + '...' if len(obj.note) > 60 else obj.note
    note_short.short_description = 'Комментарий'

    def photo_thumb(self, obj):
        if obj.photo:
            return format_html('<img src="{}" height="40"/>', obj.get_photo_url())
        return '—'
    photo_thumb.short_description = 'Фото'
