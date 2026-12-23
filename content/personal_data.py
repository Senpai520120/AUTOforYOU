"""Best-effort detector of personal data in public texts. Names cannot be detected: the admin warns about them."""
import re

# Plates use only the letters that look the same in Cyrillic and Latin. With separators they are matched
# in upper case only, otherwise «на 1500 км» would look like a plate.
_PLATE_LETTER = '[ABCEHIKMOPTXАВСЕНІКМОРТХ]'

_PATTERNS = (
    ('VIN', re.compile(r'(?<![A-Z0-9])(?=[A-Z0-9]*\d)[A-HJ-NPR-Z0-9]{17}(?![A-Z0-9])', re.IGNORECASE)),
    ('номер авто', re.compile(rf'(?<!\w){_PLATE_LETTER}{{2}}[ -]?\d{{4}}[ -]?{_PLATE_LETTER}{{2}}(?!\w)')),
    ('номер авто', re.compile(rf'(?<!\w){_PLATE_LETTER}{{2}}\d{{4}}{_PLATE_LETTER}{{2}}(?!\w)', re.IGNORECASE)),
    # A local number starts with 0; the lookbehinds keep «1 000 000 000» out.
    ('телефон', re.compile(r'(?<!\d)(?<!\d[ -])(?:38[ -]?)?\(?0\d{2}\)?(?:[ -]?\d){7}(?!\d)')),
    ('телефон', re.compile(r'\+\d(?:[ ()-]?\d){9,}')),
    ('email або нік', re.compile(r'[\w.+-]+@[\w-]+\.\w+|(?<!\w)@\w{4,}|t\.me/', re.IGNORECASE)),
)


def find_personal_data(*texts: str) -> str | None:
    """Kind of the first personal data found, or None."""
    for kind, pattern in _PATTERNS:
        if any(pattern.search(text or '') for text in texts):
            return kind
    return None
