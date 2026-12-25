"""What the loaded register knows about one car (9.62). Reads only the active imports."""
from django.db.models import Max

from .models import MvsImport, MvsImportStatus, MvsRegistration
from .mvs import DATASET_URL, LICENSE_NAME, LICENSE_URL

# Volumes in an ad are typed in litres with one decimal and often rounded up: 2143 cm3 is «2.2», 1248 is «1.3».
ENGINE_TOLERANCE_CC = 100


def operations(vin):
    return MvsRegistration.objects.filter(
        vin=vin, batch__status=MvsImportStatus.ACTIVE).order_by('reg_date', 'pk')


def _fuel_types(registry_fuel):
    """Fuel types of an ad that agree with the register's wording; empty - nothing to compare."""
    text = registry_fuel.upper()
    electric = 'ЕЛЕКТРО' in text
    petrol, diesel, gas = 'БЕНЗИН' in text, 'ДИЗЕЛ' in text, 'ГАЗ' in text
    if electric:
        return {'hybrid'} if petrol or diesel or gas else {'electric'}
    found = {name for name, present in (('petrol', petrol), ('diesel', diesel), ('gas', gas)) if present}
    # a mild or plug-in hybrid is often registered by its engine fuel only
    return found | {'hybrid'} if petrol or diesel else found


def _compare(listing, latest):
    """True / False for each field; None - nothing to compare or not telling."""
    fuels = _fuel_types(latest.fuel)
    # one year apart is usual (model year against year of make), so it says nothing either way
    years_apart = abs(latest.make_year - listing.year) if latest.make_year else 1
    return {
        'year_matches': None if years_apart == 1 else years_apart == 0,
        'fuel_matches': listing.fuel_type in fuels if fuels else None,
        'engine_matches': abs(latest.engine_cc - listing.engine_cc) <= ENGINE_TOLERANCE_CC
        if latest.engine_cc and listing.engine_cc else None,
    }


def summary(listing, *, detailed):
    """The public part: no VIN and no dates of operations. None - nothing is loaded yet.

    Without `detailed` (the seller hid the VIN) only a verdict: the year of the first record and the number of
    operations would tell about a car the buyer cannot identify.
    """
    active = MvsImport.objects.filter(status=MvsImportStatus.ACTIVE)
    years = sorted(active.values_list('source_year', flat=True))
    if not years:
        return None
    rows = list(operations(listing.vin))
    compared = _compare(listing, rows[-1]) if rows else dict.fromkeys(
        ('year_matches', 'fuel_matches', 'engine_matches'))
    result = {
        'loaded_years': years,
        'slice_date': active.aggregate(Max('slice_date'))['slice_date__max'],
        'source_url': DATASET_URL,
        'license': LICENSE_NAME,
        'license_url': LICENSE_URL,
    }
    if not detailed:
        verdict = 'differs' if False in compared.values() else 'matches'
        return {**result, 'verdict': verdict if rows else 'not_found'}
    return {
        **result,
        **compared,
        'in_registry': bool(rows),
        'first_record_year': rows[0].reg_date.year if rows else None,
        'operations_count': len(rows),
    }
