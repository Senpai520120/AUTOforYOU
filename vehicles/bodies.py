"""Which bodies a model usually has, by the open MVS register: a hint for the seller, never a refusal."""
from collections import Counter

from .catalog import normalize_key

# The register has no crossovers and minivans of its own: they are written as «УНІВЕРСАЛ» or «ПАСАЖИРСЬКИЙ»,
# small
# crossovers as «ХЕТЧБЕК» too. A body that may hide behind a register name is never questioned.
REGISTER_BODIES = {
    'СЕДАН': ('sedan',),
    'ХЕТЧБЕК': ('hatchback', 'suv'),
    'УНІВЕРСАЛ': ('wagon', 'suv', 'minivan'),
    'КУПЕ': ('coupe',),
    'КАБРІОЛЕТ': ('convertible',),
    'ПІКАП': ('pickup',),
    'ПАСАЖИРСЬКИЙ': ('minivan',),
    'ВАНТАЖОПАСАЖИРСЬКИЙ': ('minivan',),
}
MIN_CARS = 30        # fewer registrations say nothing about a model
MIN_SHARE = 0.02     # rarer bodies are mostly typing errors of the register: 9 sedans among 22 000 Golfs


def usual_bodies(counts: Counter) -> list[str]:
    """Body types of the site for {body of the register: cars}; empty when there is too little data."""
    known = {name: cars for name, cars in counts.items() if name in REGISTER_BODIES}
    total = sum(known.values())
    if total < MIN_CARS:
        return []
    return sorted({body for name, cars in known.items() if cars >= total * MIN_SHARE for body in REGISTER_BODIES[name]})


def is_unusual_body(model_id, body: str) -> bool:
    from .models import VehicleModel

    usual = VehicleModel.objects.filter(pk=model_id).values_list('usual_bodies', flat=True).first()
    return bool(usual) and body != 'other' and body not in usual


def save_usual_bodies(counts: dict[tuple[str, str], Counter]) -> int:
    """Updates the catalogue from {(make, model) of the register: its bodies}; the number of models with a hint."""
    from .models import VehicleModel

    by_key: dict[tuple[str, str], Counter] = {}
    for (make, model), bodies in counts.items():
        by_key.setdefault((normalize_key(make), normalize_key(model)), Counter()).update(bodies)

    models = list(VehicleModel.objects.select_related('make').prefetch_related('aliases', 'make__aliases'))
    for model in models:
        makes = {model.make.search_key, *(a.alias for a in model.make.aliases.all())}
        names = {model.search_key, *(a.alias for a in model.aliases.all())}
        found = Counter()
        for key in {(make, name) for make in makes for name in names}:
            found.update(by_key.get(key, {}))
        model.usual_bodies = usual_bodies(found)
    VehicleModel.objects.bulk_update(models, ['usual_bodies'], batch_size=500)
    return sum(bool(model.usual_bodies) for model in models)
