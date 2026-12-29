from django.core.exceptions import ValidationError
from django.db import models

from core.uploads import SanitizedImageField, UuidUploadTo

from .catalog import clean_name, normalize_key, unique_slug


class Vehicle(models.Model):
    class FuelType(models.TextChoices):
        PETROL = 'petrol', 'Бензин'
        DIESEL = 'diesel', 'Дизель'
        ELECTRIC = 'electric', 'Електро'
        HYBRID = 'hybrid', 'Гібрид'

    class SourceAuction(models.TextChoices):
        COPART = 'copart', 'Copart'
        IAAI = 'iaai', 'IAAI'
        OTHER = 'other', 'Другой'

    vin = models.CharField(max_length=17, unique=True, verbose_name='VIN')
    make = models.CharField(max_length=50, verbose_name='Марка')
    model = models.CharField(max_length=50, verbose_name='Модель')
    year = models.PositiveSmallIntegerField(verbose_name='Рік випуску')
    engine_cc = models.PositiveIntegerField(verbose_name='Об’єм двигуна (см³)')
    fuel_type = models.CharField(max_length=10, choices=FuelType.choices, default=FuelType.PETROL, verbose_name='Тип пального')
    mileage_km = models.PositiveIntegerField(default=0, verbose_name='Пробег (км)')
    damage_type = models.CharField(max_length=100, blank=True, verbose_name='Тип пошкодження')
    source_auction = models.CharField(max_length=10, choices=SourceAuction.choices, default=SourceAuction.COPART, verbose_name='Аукцион')
    lot_number = models.CharField(max_length=50, blank=True, verbose_name='Номер лота')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Автомобіль'
        verbose_name_plural = 'Автомобілі'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['fuel_type'], name='vehicle_fuel_type_idx'),
        ]

    def __str__(self):
        return f'{self.year} {self.make} {self.model} ({self.vin})'


class VehicleImage(models.Model):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name='images')
    # Type by content, without EXIF, uuid name (task 1.10, core/uploads.py).
    image = SanitizedImageField(upload_to=UuidUploadTo('vehicle_photos'), blank=True, null=True)
    # photos in S3 — prompt 7 (here the source URL is stored until it is moved to the storage)
    source_url = models.CharField(max_length=500, blank=True, verbose_name='Адреса джерела фото')
    is_primary = models.BooleanField(default=False, verbose_name='Главное фото')
    # Set only on photos a lot source stored: withdrawing its permission removes these and no others.
    lot_source = models.ForeignKey(
        'integrations.LotSource', on_delete=models.SET_NULL, null=True, blank=True, editable=False,
        related_name='photos',
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Фото автомобиля'
        verbose_name_plural = 'Фото автомобилей'


# --- Make/model catalogue (8.1): data edited in the admin, used by the C2C listings ---

class CatalogName(models.Model):
    """Common part of a make and a model: display name, slug and the key used to compare spellings."""
    name = models.CharField(max_length=100, verbose_name='Назва')
    slug = models.SlugField(max_length=100, allow_unicode=True, blank=True)
    search_key = models.CharField(max_length=100, editable=False)
    is_active = models.BooleanField(default=True, verbose_name='Активна')

    class Meta:
        abstract = True

    def siblings(self):
        """Records among which the name and the slug must be unique."""
        raise NotImplementedError

    def clean(self):
        if self.siblings().filter(search_key=normalize_key(self.name)).exclude(pk=self.pk).exists():
            raise ValidationError({'name': 'Така назва вже є в довіднику.'})

    def save(self, *args, **kwargs):
        self.name = clean_name(self.name)
        self.search_key = normalize_key(self.name)
        if not self.slug:
            self.slug = unique_slug(self.siblings().exclude(pk=self.pk), self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class VehicleMake(CatalogName):
    sort_order = models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')

    class Meta:
        verbose_name = 'Марка'
        verbose_name_plural = 'Марки'
        ordering = ['sort_order', 'name']
        constraints = [
            models.UniqueConstraint(fields=['slug'], name='vehiclemake_slug_uniq'),
            models.UniqueConstraint(fields=['search_key'], name='vehiclemake_key_uniq'),
        ]

    def siblings(self):
        return VehicleMake.objects.all()


class VehicleModel(CatalogName):
    make = models.ForeignKey(VehicleMake, on_delete=models.PROTECT, related_name='models', verbose_name='Марка')
    # filled by import_model_bodies; empty - nothing is known, no hint
    usual_bodies = models.JSONField(default=list, blank=True, editable=False, verbose_name='Звичні кузови')

    class Meta:
        verbose_name = 'Модель'
        verbose_name_plural = 'Моделі'
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['make', 'slug'], name='vehiclemodel_slug_uniq'),
            models.UniqueConstraint(fields=['make', 'search_key'], name='vehiclemodel_key_uniq'),
        ]

    def siblings(self):
        return VehicleModel.objects.filter(make_id=self.make_id)


class CatalogAlias(models.Model):
    """Another spelling («vw»), stored in the normalised form."""
    alias = models.CharField(max_length=100, verbose_name='Синонім')

    class Meta:
        abstract = True

    def clean_fields(self, exclude=None):
        self.alias = normalize_key(self.alias)
        super().clean_fields(exclude=exclude)

    def save(self, *args, **kwargs):
        self.alias = normalize_key(self.alias)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.alias


class VehicleMakeAlias(CatalogAlias):
    make = models.ForeignKey(VehicleMake, on_delete=models.CASCADE, related_name='aliases', verbose_name='Марка')

    class Meta:
        verbose_name = 'Синонім марки'
        verbose_name_plural = 'Синоніми марки'
        constraints = [models.UniqueConstraint(fields=['alias'], name='vehiclemakealias_uniq')]


class VehicleModelAlias(CatalogAlias):
    model = models.ForeignKey(VehicleModel, on_delete=models.CASCADE, related_name='aliases', verbose_name='Модель')

    class Meta:
        verbose_name = 'Синонім моделі'
        verbose_name_plural = 'Синоніми моделі'
        constraints = [models.UniqueConstraint(fields=['model', 'alias'], name='vehiclemodelalias_uniq')]
