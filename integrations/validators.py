"""Validators for external API inputs (task 3.2a). Only VIN for now; registry number — when unfrozen."""
import re

# ISO 3779: 17 characters, letters I, O, Q are forbidden.
VIN_RE = re.compile(r'[A-HJ-NPR-Z0-9]{17}')

VIN_ERROR_MESSAGE = 'VIN має містити 17 символів: цифри та латинські літери, крім I, O, Q.'


def normalize_vin(raw) -> str:
    return str(raw or '').strip().upper()


def is_valid_vin(vin: str) -> bool:
    """fullmatch: `$` would let a trailing newline through."""
    return bool(VIN_RE.fullmatch(vin))
