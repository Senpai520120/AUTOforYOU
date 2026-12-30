"""A form sent before the page's JavaScript has loaded is sent by the browser itself (OWASP ZAP).

Without a method that is a GET: the password, e-mail, phone or free text lands in the URL, the browser
history and the server logs. So every <form> says method="post", except the search forms listed here.
"""

import re
from pathlib import Path

from django.test import SimpleTestCase

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

# File -> number of its forms that are searches: their fields are meant to be in the address bar.
GET_FORMS = {
    "app/calculator/CalculatorView.tsx": 1,
    "app/services/[category]/page.tsx": 1,
    "components/home/HomeHero.tsx": 2,
    "components/local/LocalListingFilters.tsx": 1,
}
# What must never be a field of a GET form.
PERSONAL_FIELD_RE = re.compile(r"""type=["'](?:password|email|tel)["']|<textarea|<PasswordInput|<PhoneInput""")


def _opening_tag_end(source, start):
    """Index of the `>` that closes the tag at `start`: a `>` inside {...} belongs to an expression."""
    depth = 0
    for index in range(start, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        elif char == ">" and depth == 0:
            return index
    raise ValueError(f"unclosed <form at offset {start}")


def _forms():
    """(file, opening tag, whole element) of every <form> in the pages and components."""
    for folder in ("app", "components"):
        for path in sorted((FRONTEND / folder).rglob("*.tsx")):
            source = path.read_text(encoding="utf-8")
            for match in re.finditer(r"<form\b", source):
                tag = source[match.start() : _opening_tag_end(source, match.start()) + 1]
                element = source[match.start() : source.index("</form>", match.start())]
                yield path.relative_to(FRONTEND).as_posix(), tag, element


class TestFrontendFormsDoNotLeakIntoTheUrl(SimpleTestCase):
    def test_only_the_listed_search_forms_are_not_post(self):
        found = {}
        for name, tag, _ in _forms():
            if 'method="post"' not in tag:
                found[name] = found.get(name, 0) + 1
        self.assertEqual(found, GET_FORMS)

    def test_search_forms_have_no_personal_field(self):
        hits = [
            name for name, tag, element in _forms() if 'method="post"' not in tag and PERSONAL_FIELD_RE.search(element)
        ]
        self.assertEqual(hits, [])
