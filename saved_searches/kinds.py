from core.c2c import c2c_public_posting_enabled
from core.modules import module_enabled

from .models import SavedSearchKind


def available_kinds() -> list[str]:
    """Kinds whose catalog is open now; searches of the others are neither shown nor matched."""
    kinds = []
    if c2c_public_posting_enabled():
        kinds.append(SavedSearchKind.LOCAL)
    if module_enabled('lots'):
        kinds.append(SavedSearchKind.LOT)
    return kinds
