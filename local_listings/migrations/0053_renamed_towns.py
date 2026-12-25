from django.db import migrations

# not real places of these regions: a town of the neighbouring region and a name no settlement bears
WRONG = (('Дніпропетровська область', 'Дніпрорудне'), ('Миколаївська область', 'Жовтневе'))


def forwards(apps, schema_editor):
    """Bring the towns of the seed up to date. Rows are renamed or hidden, never deleted: ads refer to them."""
    from local_listings.geo import fill_coordinates
    from local_listings.places import RENAMED_TOWNS, normalize_place_name, slugify_uk

    City = apps.get_model('local_listings', 'City')
    # rows with a registry code are the registry's business
    seeded = City.objects.filter(is_major=True, katottg=None)
    for region, former, present in RENAMED_TOWNS:
        city = seeded.filter(region__name=region, name=former).first()
        if city is None:
            continue
        same_region = City.objects.filter(region_id=city.region_id)
        twin = same_region.filter(search_name=normalize_place_name(present)).order_by('-is_major', 'pk').first()
        if twin is not None:
            City.objects.filter(pk=twin.pk).update(is_major=True)
            City.objects.filter(pk=city.pk).update(is_active=False)
            continue
        slug = slugify_uk(present)
        if same_region.filter(slug=slug).exists():
            slug = city.slug
        City.objects.filter(pk=city.pk).update(name=present, search_name=normalize_place_name(present), slug=slug)
    for region, name in WRONG:
        seeded.filter(region__name=region, name=name).update(is_active=False)
    fill_coordinates(City)


class Migration(migrations.Migration):

    dependencies = [('local_listings', '0052_dealer_feed')]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
