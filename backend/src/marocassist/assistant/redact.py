"""Redaction of a question before the model and before storage (Phase 4
architecture report 5.7, security review T4-1).

`redact(text, lang)` replaces what looks like personal data with a typed
placeholder in the question's language (`[e-mail]`, `[telefoonnummer]`,
...) and says which kinds it replaced, so the UI can show a notice:

- links with a query string, e-mail addresses;
- IBANs (mod-97 checked), card numbers (Luhn checked);
- BSN (eleven-test), CNIE and passport-like letter-digit codes;
- dates next to a birth word in one of the four languages;
- Dutch postcodes, with a house number that follows them;
- phone numbers (nine or more digits; NL, BE, FR, MA formats and E.164).

Patterns are shared with the knowledge PII scan (`knowledge.pii`) where
they fit. Appointment dates, times, fees and years are left alone: a date
is only removed next to a birth word, and a phone candidate that contains
a date is not a phone number. Arabic-Indic digits are matched as digits.

Invisible format characters (zero-width spaces, direction marks, soft
hyphens; Unicode category Cf) and control characters other than line
breaks and tabs are removed first: one inside a phone number or an IBAN
would otherwise hide it from every pattern (code security review P4-R1).

Free text cannot be redacted completely (names, rare formats); the consent
text asks users not to enter identifiers (security review P4-S1).
Redaction applies to the user's question only, never to knowledge content
or source cards.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from marocassist.knowledge.pii import (
    BSN,
    DIGITS,
    DOCUMENT_NUMBER,
    EMAIL,
    IBAN,
    PHONE,
    PHONE_MIN_DIGITS,
    is_bsn,
)

PLACEHOLDERS: Final[dict[str, dict[str, str]]] = {
    "nl": {
        "link": "[link]",
        "email": "[e-mail]",
        "iban": "[IBAN]",
        "card": "[kaartnummer]",
        "bsn": "[BSN]",
        "document": "[documentnummer]",
        "birth_date": "[geboortedatum]",
        "postcode": "[postcode]",
        "phone": "[telefoonnummer]",
    },
    "fr": {
        "link": "[lien]",
        "email": "[e-mail]",
        "iban": "[IBAN]",
        "card": "[num\u00e9ro de carte]",
        "bsn": "[BSN]",
        "document": "[num\u00e9ro de document]",
        "birth_date": "[date de naissance]",
        "postcode": "[code postal]",
        "phone": "[num\u00e9ro de t\u00e9l\u00e9phone]",
    },
    "ar": {
        "link": "[\u0631\u0627\u0628\u0637]",
        "email": "[\u0628\u0631\u064a\u062f \u0625\u0644\u0643\u062a\u0631\u0648\u0646\u064a]",
        "iban": "[IBAN]",
        "card": "[\u0631\u0642\u0645 \u0628\u0637\u0627\u0642\u0629]",
        "bsn": "[BSN]",
        "document": "[\u0631\u0642\u0645 \u0648\u062b\u064a\u0642\u0629]",
        "birth_date": "[\u062a\u0627\u0631\u064a\u062e \u0627\u0644\u0645\u064a\u0644\u0627\u062f]",
        "postcode": "[\u0631\u0645\u0632 \u0628\u0631\u064a\u062f\u064a]",
        "phone": "[\u0631\u0642\u0645 \u0647\u0627\u062a\u0641]",
    },
    "en": {
        "link": "[link]",
        "email": "[e-mail]",
        "iban": "[IBAN]",
        "card": "[card number]",
        "bsn": "[BSN]",
        "document": "[document number]",
        "birth_date": "[birth date]",
        "postcode": "[postcode]",
        "phone": "[phone number]",
    },
}

_LINK: Final = re.compile(r"(?:https?://|www\.)[^\s?#]+\?\S+", re.IGNORECASE)
# Upper case with or without spaces, or lower case written as one word (a
# case-blind match would take the next word into the last group).
_IBAN: Final = re.compile(rf"{IBAN.pattern}|\b[a-z]{{2}}\d{{2}}[a-z0-9]{{10,30}}\b")
_CARD: Final = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_DOCUMENT: Final = re.compile(DOCUMENT_NUMBER.pattern, re.IGNORECASE)
# Dutch passport and identity card numbers: nine letters and digits (no O).
_DUTCH_DOCUMENT: Final = re.compile(r"\b[A-NP-Z]{2}[A-NP-Z0-9]{6}\d\b", re.IGNORECASE)
_POSTCODE: Final = re.compile(
    r"(?<!\w)[1-9]\d{3}(?:\s?[A-Z]{2}|[a-z]{2})(?!\w)(?:\s*,?\s*\d{1,5}(?:[a-zA-Z](?!\w))?)?"
)

_MONTHS: Final = (
    "januari|februari|maart|april|mei|juni|juli|augustus|september|oktober|november|december|"
    "janvier|f\u00e9vrier|fevrier|mars|avril|mai|juin|juillet|ao\u00fbt|aout|septembre|octobre|"
    "novembre|d\u00e9cembre|decembre|"
    "january|february|march|may|june|july|august|october"
)
_DATE: Final = re.compile(
    r"(?<!\d)(?:\d{1,2}[-./]\d{1,2}[-./](?:19|20)?\d{2}|(?:19|20)\d{2}[-./]\d{1,2}[-./]\d{1,2})"
    r"(?!\d)"
    rf"|(?<!\d)\d{{1,2}}(?:er)?\s+(?:{_MONTHS})\s+(?:19|20)\d{{2}}(?!\d)"
    rf"|\b(?:{_MONTHS})\s+\d{{1,2}},?\s+(?:19|20)\d{{2}}(?!\d)",
    re.IGNORECASE,
)
_BIRTH_WORD: Final = re.compile(
    r"\b(?:geboren|geboortedatum|geb\.|n\u00e9e?|naissance|born|birth|dob)"
    r"|\u0648\u0644\u062f|\u0645\u0648\u0627\u0644\u064a\u062f|\u0627\u0644\u0645\u064a\u0644\u0627\u062f|\u0627\u0632\u062f\u0627\u062f|\u0627\u0632\u062f\u062f|\u0627\u0632\u062f\u064a\u0627\u062f",
    re.IGNORECASE,
)
_BIRTH_WINDOW: Final = 40


@dataclass(frozen=True)
class Redaction:
    text: str
    kinds: tuple[str, ...]  # sorted, each once; empty when nothing was replaced


def _iban_valid(candidate: str) -> bool:
    value = re.sub(r"\s", "", candidate).upper()
    digits = "".join(str(int(c, 36)) for c in value[4:] + value[:4])
    return int(digits) % 97 == 1


def _luhn_valid(candidate: str) -> bool:
    total = 0
    for index, char in enumerate(reversed([c for c in candidate if c.isdigit()])):
        digit = int(char) * (2 if index % 2 else 1)
        total += digit - 9 if digit > 9 else digit
    return total % 10 == 0


def _is_birth_date(text: str, start: int, end: int) -> bool:
    window = text[max(0, start - _BIRTH_WINDOW) : end + _BIRTH_WINDOW]
    return _BIRTH_WORD.search(window) is not None


def _is_phone(candidate: str) -> bool:
    return sum(c.isdigit() for c in candidate) >= PHONE_MIN_DIGITS and not _DATE.search(candidate)


Accept = Callable[[str, str, int, int], bool]

# In order: a link may hold an e-mail address, and an IBAN or a card number
# holds phone-like digit runs.
_RULES: Final[tuple[tuple[str, re.Pattern[str], Accept | None], ...]] = (
    ("link", _LINK, None),
    ("email", EMAIL, None),
    ("iban", _IBAN, lambda m, _t, _s, _e: _iban_valid(m)),
    ("card", _CARD, lambda m, _t, _s, _e: _luhn_valid(m)),
    ("bsn", BSN, lambda m, _t, _s, _e: is_bsn(m)),
    ("document", _DOCUMENT, None),
    ("document", _DUTCH_DOCUMENT, lambda m, _t, _s, _e: sum(c.isdigit() for c in m) >= 2),
    ("birth_date", _DATE, lambda _m, t, s, e: _is_birth_date(t, s, e)),
    ("postcode", _POSTCODE, None),
    ("phone", PHONE, lambda m, _t, _s, _e: _is_phone(m)),
)


def redact(text: str, lang: str) -> Redaction:
    """`text` with personal data replaced by placeholders in `lang`
    (one of nl, fr, ar, en)."""
    placeholders = PLACEHOLDERS[lang]
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cf", "Cc"))
    kinds: set[str] = set()
    for kind, pattern, accept in _RULES:
        # Arabic-Indic digits map one to one, so spans in the translated
        # text are spans in the original.
        plain = text.translate(DIGITS)
        spans = [
            m.span()
            for m in pattern.finditer(plain)
            if accept is None or accept(m.group(), plain, m.start(), m.end())
        ]
        for start, end in reversed(spans):
            text = text[:start] + placeholders[kind] + text[end:]
        if spans:
            kinds.add(kind)
    return Redaction(text=text, kinds=tuple(sorted(kinds)))
