"""Lead validators: control characters and silent normalization of attribution."""
import re

# Cleaning the visit source is shared by the lead, registration and the listing (2.14): core/attribution.py.
from core.attribution import URL_MAX_LEN, UTM_KEYS, UTM_MAX_LEN, clean_attribution  # noqa: F401

# Shared with the contact form (feedback): text typed by a guest.
CONTROL_CHARS = re.compile(r'[\x00-\x1f\x7f]')
CONTROL_CHARS_MULTILINE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')  # tab, LF, CR allowed
CONTROL_CHARS_MESSAGE = 'Недопустимі керуючі символи.'
