"""Query preparation for knowledge search (Phase 3 WP C; search architecture
section 4). Pure Python: no database, no I/O.

A user's query is untrusted. It is capped, NFKC-normalised, stripped of
control, format (bidi, zero-width) and other invisible characters, and
reduced to plain words. The words are passed to `knowledge_search()` as
arrays of plain terms (`TsQuery`, migration 0004), which the SQL turns into
phrases with `phraseto_tsquery`, so nothing a user typed is ever parsed as
tsquery syntax.

The Arabic folding mirrors the SQL normaliser `kn_normalise_arabic` in
migration 0003 (a test keeps the two identical). Accents and case are folded
again in SQL by `kn_normalise`, on both the index and the query side.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Literal

LANGS: tuple[str, ...] = ("nl", "fr", "ar", "en")
DEFAULT_LANG = "nl"
MAX_QUERY_CHARS = 256
MAX_WORDS = 12
MAX_ALTERNATIVES = 6


def _arabic_table() -> tuple[str, str, str]:
    """(from, to, deleted): the same characters as the SQL translate()."""
    alef, heh, yeh = chr(0x0627), chr(0x0647), chr(0x064A)
    mapped_from = "".join(chr(c) for c in (0x0623, 0x0625, 0x0622, 0x0671, 0x0629, 0x0649))
    mapped_to = alef * 4 + heh + yeh
    digits_from = "".join(chr(c) for c in range(0x0660, 0x066A)) + "".join(
        chr(c) for c in range(0x06F0, 0x06FA)
    )
    digits_to = "0123456789" * 2
    deleted = "".join(chr(c) for c in range(0x064B, 0x0653)) + chr(0x0670) + chr(0x0640)
    return mapped_from + digits_from, mapped_to + digits_to, deleted


ARABIC_FROM, ARABIC_TO, ARABIC_DELETED = _arabic_table()
_ARABIC = str.maketrans(ARABIC_FROM, ARABIC_TO, ARABIC_DELETED)

# Letters and digits only: everything else (punctuation, operators, quotes,
# symbols) separates words.
_WORD = re.compile(r"[^\W_]+")
# A bare "or" is not searched: it was an operator for websearch_to_tsquery
# (migration 0003) and names nothing.
_OPERATOR_WORDS = frozenset({"or"})

# Small, high-frequency hint words per language. They only choose an extra
# search language; the UI language is always searched.
_HINTS: Mapping[str, frozenset[str]] = {
    "nl": frozenset(
        "de het een ik mijn hoe wat waar wanneer kan moet voor van bij met niet "
        "aanvragen verlengen paspoort consulaat afspraak kosten nodig welke "
        "geboorteakte huwelijk kind".split()
    ),
    "fr": frozenset(
        "le la les un une je mon ma mes comment quoi quand pour du des au est "
        "faut demande renouveler passeport consulat rendez vous acte naissance "
        "mariage enfant combien quels".split()
    ),
    "en": frozenset(
        "the a an my how what where when can must for of with is do does need "
        "apply renew passport consulate appointment birth certificate marriage "
        "child cost which".split()
    ),
}
_FRENCH_LETTERS = frozenset(
    "\u00e9\u00e8\u00ea\u00eb\u00e0\u00e2\u00e7\u00f9\u00fb\u00f4\u00ee\u00ef\u0153"
)


@dataclass(frozen=True)
class PreparedQuery:
    text: str
    words: tuple[str, ...]
    detected: str | None
    langs: tuple[str, ...]
    # KB-3 word classes (see the section "Query word classes").
    content: tuple[str, ...] = ()
    generic: tuple[str, ...] = ()
    consulate_words: tuple[str, ...] = ()
    consulate: str | None = None
    # KB-3.6: what the query is about (see `jurisdiction`).
    scope: str = "consular"


def _visible(char: str) -> bool:
    return unicodedata.category(char)[0] != "C"


def clean(query: str) -> str:
    """Cap, NFKC, replace invisible characters by spaces, fold Arabic,
    collapse whitespace."""
    text = unicodedata.normalize("NFKC", query[: MAX_QUERY_CHARS * 2])
    text = "".join(ch if _visible(ch) else " " for ch in text)
    text = text.translate(_ARABIC)
    return " ".join(text.split())[:MAX_QUERY_CHARS]


def tokenise(text: str) -> list[str]:
    """Lowercased words without duplicates, operator words removed, at most
    MAX_WORDS. A single character is kept only when it is a digit."""
    words: list[str] = []
    for match in _WORD.finditer(text.lower()):
        word = match.group()
        if word in _OPERATOR_WORDS or (len(word) == 1 and not word.isdigit()):
            continue
        if word not in words:
            words.append(word)
        if len(words) == MAX_WORDS:
            break
    return words


def _is_arabic(char: str) -> bool:
    return "\u0600" <= char <= "\u06ff" or "\u0750" <= char <= "\u077f"


def detect_language(text: str) -> str | None:
    """Arabic by script; NL, FR or EN by hint words (French accented letters
    count for French). None when nothing decides."""
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return None
    if sum(1 for ch in letters if _is_arabic(ch)) / len(letters) >= 0.3:
        return "ar"
    lowered = text.lower()
    words = [m.group() for m in _WORD.finditer(lowered)]
    scores = {lang: sum(1 for w in words if w in hints) for lang, hints in _HINTS.items()}
    scores["fr"] += sum(1 for ch in lowered if ch in _FRENCH_LETTERS)
    best = max(scores.values())
    leaders = [lang for lang, score in scores.items() if score == best]
    if best == 0 or len(leaders) > 1:
        return None
    return leaders[0]


def query_langs(ui_lang: str, detected: str | None) -> tuple[str, ...]:
    """The UI language first, then the detected query language."""
    first = ui_lang if ui_lang in LANGS else DEFAULT_LANG
    if detected and detected != first:
        return (first, detected)
    return (first,)


# --- Query word classes (KB-3) -----------------------------------------------------
#
# A query word is a *function word* (it carries no topic), a *generic word*
# (it names the domain itself, so every item matches it: consulate, Morocco,
# the Netherlands), part of a *consulate name*, or a *content word*. Only
# content words decide relevance. The lists are deliberately small and hold
# only words whose meaning is not in doubt; the Darija entries are spelling
# variants of common Darija function words, never translations of content.
# Arabic entries pass through `clean()` like a query does (alef forms folded,
# teh marbuta to heh, alef maksura to yeh). Escapes keep this file ASCII.


def _folded(words: str) -> frozenset[str]:
    return frozenset(w for w in (clean(x).lower() for x in words.split()) if w)


FUNCTION_WORDS: frozenset[str] = _folded(
    # Dutch
    "de het een ik mijn je jij u uw hoe wat waar wanneer welke wie kan moet mag wil "
    "voor van bij met in op aan te om en of naar is zijn ben heb heeft wordt worden "
    "er dat dit deze nu ook nog niet al me ze we wij hun hij zij "
    # French
    "le la les un une des du de au aux et ou o\u00f9 je mon ma mes ton ta tes votre vos "
    "pour par avec sans dans en sur est sont faut comment quoi quel quelle quels "
    "quelles quand combien qui que qu ce cette ces il elle on nous vous dois peut "
    # English
    "the a an my your how what where when which who can must should for of with "
    "in on at to and or is are do does need want get "
    # Darija, Latin script: kifach (how), bghit/bghina (I/we want), ndir (I do),
    # dyal (of), wach (question particle), chno (what), fin (where), chhal (how
    # much), khassni (I need), lia (to me), bach (in order to), chi (some),
    # haja (thing), m3a (with), 3nd (at), wla (or; also "became", as in
    # "fin wla", where is it now), kayn/kayna (there is), bjouj (both)
    "wla kayn kayna bjouj jouj "
    # KB-3.7: fl, dl, bl (f/d/b written together with the article l: in the,
    # of the, with the), li and lli (that, who), ana (I), khass/khassna (one
    # must, we must)
    "fl dl bl li lli ana khass khassna "
    "kifach kifash kifch bghit bghina ndir ndiro dyal dial diali dyali wach "
    "chno chnou achno fin chhal ch7al khassni khasni lia liya bach chi haja m3a 3nd "
    # Darija, Arabic script: the same words, jat (is located, in "fin jat")
    # wla (or), kayn (there is) and bjouj (both)
    "\u0643\u064a\u0641\u0627\u0634 \u0628\u063a\u064a\u062a \u0628\u063a\u064a\u0646\u0627 "
    "\u0646\u062f\u064a\u0631 \u062f\u064a\u0627\u0644 \u062f\u064a\u0627\u0644\u064a "
    "\u0648\u0627\u0634 \u0634\u0646\u0648 \u0641\u064a\u0646 \u0634\u062d\u0627\u0644 "
    "\u062e\u0627\u0635\u0646\u064a \u0644\u064a\u0627 \u0628\u0627\u0634 \u0634\u064a "
    "\u062c\u0627\u062a \u0648\u0644\u0627 \u0643\u0627\u064a\u0646 \u0628\u062c\u0648\u062c "
    # KB-3.7: lli (that, who), dyalo / dyalha (his, her)
    "\u0627\u0644\u0644\u064a \u062f\u064a\u0627\u0644\u0648 \u062f\u064a\u0627\u0644\u0647\u0627 "
    # Modern Standard Arabic: in, from, to, on, about, what (2x), how,
    # question particle, or, with, how much, which (f, m), I want, this (m, f),
    # for me
    "\u0641\u064a \u0645\u0646 \u0627\u0644\u0649 \u0639\u0644\u0649 \u0639\u0646 "
    "\u0645\u0627 \u0645\u0627\u0630\u0627 \u0643\u064a\u0641 \u0647\u0644 \u0627\u0648 "
    "\u0645\u0639 \u0643\u0645 \u0627\u0644\u062a\u064a \u0627\u0644\u0630\u064a "
    "\u0627\u0631\u064a\u062f \u0647\u0630\u0627 \u0647\u0630\u0647 \u0644\u064a"
)

GENERIC_WORDS: frozenset[str] = _folded(
    "consulaat consulaten consulat consulats consulate consulates "
    "marokko marokkaans marokkaanse maroc marocain marocaine marocains morocco moroccan "
    "nederland pays bas netherlands hollanda lmghrib lblad "
    # certificate: nearly every consular document is one, so the word alone
    # does not tell the services apart (certificat de vie, de nationalite,
    # d'immatriculation); the word after it does
    "certificaat certificat certificate "
    # KB-3.8: documents / papers name no service either ("documenten",
    # "welke papieren"); Darija wra9 / wraq (papers, written l-wra9)
    "document documenten documents papieren papiers papers wra9 wraq "
    # Arabic: documents (with and without the article), Darija papers
    "\u0648\u062b\u0627\u0626\u0642 \u0627\u0644\u0648\u062b\u0627\u0626\u0642 "
    "\u0648\u0631\u0627\u0642 \u0627\u0644\u0648\u0631\u0627\u0642 "
    # Arabic: consulate, the consulate, Morocco, Moroccan (m, f, with the
    # article), the Netherlands, the country (Darija: the home country),
    # certificate
    "\u0642\u0646\u0635\u0644\u064a\u0629 \u0627\u0644\u0642\u0646\u0635\u0644\u064a\u0629 "
    "\u0627\u0644\u0645\u063a\u0631\u0628 \u0645\u063a\u0631\u0628\u064a "
    "\u0645\u063a\u0631\u0628\u064a\u0629 \u0627\u0644\u0645\u063a\u0631\u0628\u064a "
    "\u0627\u0644\u0645\u063a\u0631\u0628\u064a\u0629 \u0647\u0648\u0644\u0646\u062f\u0627 "
    "\u0627\u0644\u0628\u0644\u0627\u062f \u0634\u0647\u0627\u062f\u0629"
)

# Consulate names as word sequences, as `clean` and `tokenise` produce them.
# Only the four consulates of the product (Phase 2) and their usual
# spellings; the Rotterdam consulate is located in Schiedam (P3-D7), so
# Schiedam names it too. No other place name is a consulate.
CONSULATE_NAMES: Mapping[tuple[str, ...], str] = {
    tuple(clean(word).lower() for word in phrase.split()): code
    for phrase, code in (
        ("amsterdam", "nl-amsterdam"),
        ("\u0623\u0645\u0633\u062a\u0631\u062f\u0627\u0645", "nl-amsterdam"),
        ("rotterdam", "nl-rotterdam"),
        ("schiedam", "nl-rotterdam"),
        ("\u0631\u0648\u062a\u0631\u062f\u0627\u0645", "nl-rotterdam"),
        ("\u0633\u062e\u064a\u062f\u0627\u0645", "nl-rotterdam"),
        ("utrecht", "nl-utrecht"),
        ("\u0623\u0648\u062a\u0631\u064a\u062e\u062a", "nl-utrecht"),
        ("\u0623\u0648\u062a\u0631\u062e\u062a", "nl-utrecht"),
        ("hertogenbosch", "nl-den-bosch"),
        ("denbosch", "nl-den-bosch"),
        ("den bosch", "nl-den-bosch"),
        ("bois le duc", "nl-den-bosch"),
        ("\u062f\u0646 \u0628\u0648\u0634", "nl-den-bosch"),
        ("\u062f\u0646\u0628\u0648\u0634", "nl-den-bosch"),
    )
}

_ARTICLE = "\u0627\u0644"  # al-
_ALEF = "\u0627"
_LAM_LAM = "\u0644\u0644"  # li + al-, written lam-lam
_CONJUNCTIONS = frozenset("\u0648\u0641")  # wa-, fa-
_PREPOSITIONS = frozenset("\u0628\u0643\u0644")  # bi-, ka-, li-


def arabic_variants(word: str) -> tuple[str, ...]:
    """Forms of an Arabic-script word without a glued proclitic: the
    conjunctions wa-/fa-, then bi-/ka-/li- before the article, or li- plus
    article written lam-lam. Darija glues them the same way (fa-l-qunsuliya).
    A stem keeps at least three letters, so short words are never cut. The
    original word is always searched too: variants are extra alternatives,
    never replacements."""
    if not word or not all(_is_arabic(ch) for ch in word):
        return ()
    found: list[str] = []

    def add(stem: str) -> None:
        if len(stem) >= 3 and stem != word and stem not in found:
            found.append(stem)

    rest = word
    if rest[0] in _CONJUNCTIONS and len(rest) >= 4:
        rest = rest[1:]
        add(rest)
    if len(rest) >= 5 and rest[0] in _PREPOSITIONS and rest[1:3] == _ARTICLE:
        add(rest[1:])
    elif len(rest) >= 4 and rest.startswith(_LAM_LAM):
        add(_ARTICLE + rest[2:])
    elif len(rest) >= 5 and rest[0] in _PREPOSITIONS and rest[1] != _ALEF:
        # bi-/ka-/li- before a noun without the article (li-jawaz, for a
        # passport). The stem must keep four letters, and an alef after the
        # first letter means a loanword or "la" (la-kart), not a proclitic.
        add(rest[1:])
    return tuple(found)


_LATIN_ARTICLE_NEXT = frozenset("bcdfghjkmnpqrstvwxz0123456789")


def latin_variants(word: str) -> tuple[str, ...]:
    """Latin-script Darija writes the article l glued to the noun (lbasbor,
    lconsulat, lwra9, l3doul). The form without it is an extra alternative
    when the word has at least five characters and the l is followed by a
    consonant or a digit (a vowel after l is part of the word: lakart, la,
    loket). Dutch, French and English words practically never start with l
    plus a consonant. Never a replacement: the word itself is searched too."""
    if len(word) >= 5 and word[0] == "l" and word[1] in _LATIN_ARTICLE_NEXT and word.isascii():
        return (word[1:],)
    return ()


def variants(word: str) -> tuple[str, ...]:
    """Arabic-script or Latin-script proclitic variants of a word."""
    return arabic_variants(word) or latin_variants(word)


# --- Jurisdiction (KB-3.6) ----------------------------------------------------------
#
# The knowledge base answers questions about Moroccan consular services. A
# question about a Dutch document (a Dutch passport, Dutch nationality,
# DigiD) belongs to another authority, and a question about a Dutch
# municipality (gemeente) is not automatically a consular question. These
# lists only mark what a query is about; they say nothing about which
# authority is competent for what, and the search never tells the user
# where to go. Only words whose meaning is not in doubt are listed.

# "Dutch" as a qualifier of a document or service.
NL_QUALIFIERS: frozenset[str] = _folded(
    "nederlands nederlandse hollands hollandse "
    "n\u00e9erlandais n\u00e9erlandaise n\u00e9erlandaises neerlandais neerlandaise "
    "hollandais hollandaise dutch hollandi hollandiya "
    # Arabic: Dutch (m, f, with and without the article)
    "\u0647\u0648\u0644\u0646\u062f\u064a \u0647\u0648\u0644\u0646\u062f\u064a\u0629 "
    "\u0627\u0644\u0647\u0648\u0644\u0646\u062f\u064a "
    "\u0627\u0644\u0647\u0648\u0644\u0646\u062f\u064a\u0629"
)
# What a Dutch qualifier makes foreign: the identity documents and status
# a state gives its own citizens, and its own consulates. A Dutch birth,
# marriage or divorce certificate is different: it is the input of Moroccan
# procedures (transcription, legalisation, apostille), so "apostille
# nederlandse geboorteakte" stays a consular question.
NL_FOREIGN_NOUNS: frozenset[str] = _folded(
    "paspoort passeport passport identiteitskaart identiteitsbewijs idkaart identit\u00e9 "
    "identite identity nationaliteit nationalit\u00e9 nationalite nationality "
    "consulaat consulat consulate ambassade embassy rijbewijs basbor paspor jinsiya "
    # Arabic: passport (jawaz), card, identity, nationality (with and without
    # the article), consulate, embassy
    "\u062c\u0648\u0627\u0632 \u0627\u0644\u062c\u0648\u0627\u0632 \u0628\u0637\u0627\u0642\u0629 "
    "\u0627\u0644\u0628\u0637\u0627\u0642\u0629 \u0627\u0644\u062a\u0639\u0631\u064a\u0641 "
    "\u062c\u0646\u0633\u064a\u0629 \u0627\u0644\u062c\u0646\u0633\u064a\u0629 "
    "\u0642\u0646\u0635\u0644\u064a\u0629 \u0627\u0644\u0642\u0646\u0635\u0644\u064a\u0629 "
    "\u0633\u0641\u0627\u0631\u0629 \u0627\u0644\u0633\u0641\u0627\u0631\u0629 "
    "\u0628\u0627\u0633\u0628\u0648\u0631"
)
# Documents and registers that only a Dutch authority issues.
NL_ONLY_TERMS: frozenset[str] = _folded("digid bsn burgerservicenummer brp verblijfsvergunning ind")
# The Dutch municipality.
NL_AUTHORITIES: frozenset[str] = _folded(
    "gemeente gemeentehuis gemeenten gemeentes gemeentelijke stadhuis"
)
# Words that tie a question to Morocco: the country and its adjective, and
# services that exist only in Moroccan law or administration (CNIE, adoul,
# kafala, Darija lakart for the Moroccan identity card).
MA_ANCHORS: frozenset[str] = _folded(
    "marokko marokkaans marokkaanse marokkaan marokkanen maroc marocain marocaine "
    "marocains marocaines morocco moroccan mghrib lmghrib maghribi maghribiya "
    "cnie adoul adouls 3doul kafala lakart "
    # Arabic: Morocco, Moroccan (m, f, with the article), adoul (with and
    # without the article), kafala, Darija lakart
    "\u0627\u0644\u0645\u063a\u0631\u0628 \u0645\u063a\u0631\u0628\u064a "
    "\u0645\u063a\u0631\u0628\u064a\u0629 \u0627\u0644\u0645\u063a\u0631\u0628\u064a "
    "\u0627\u0644\u0645\u063a\u0631\u0628\u064a\u0629 \u0639\u062f\u0648\u0644 "
    "\u0627\u0644\u0639\u062f\u0648\u0644 \u0643\u0641\u0627\u0644\u0629 "
    "\u0627\u0644\u0643\u0641\u0627\u0644\u0629 \u0644\u0627\u0643\u0627\u0631\u0637"
)
# "Consulate" ties a question to a Moroccan consulate only when no Dutch
# qualifier is present ("nederlands consulaat" is the Dutch one).
CONSULATE_WORDS: frozenset[str] = _folded(
    "consulaat consulaten consulat consulats consulate consulates consulaire consulair "
    "\u0642\u0646\u0635\u0644\u064a\u0629 \u0627\u0644\u0642\u0646\u0635\u0644\u064a\u0629"
)

QueryScope = Literal["consular", "foreign", "uncertain"]


def _has(words: Sequence[str], vocabulary: frozenset[str]) -> bool:
    return any({word, *variants(word)} & vocabulary for word in words)


def jurisdiction(words: Sequence[str]) -> QueryScope:
    """What a query is about, from its words alone:
    - "foreign": it names a Dutch identity document, nationality or
      consulate (a Dutch qualifier together with one of NL_FOREIGN_NOUNS),
      or a Dutch-only register (DigiD, BSN, ...), and nothing ties it to
      Morocco. Out of scope.
    - "uncertain": it names the municipality and neither Morocco nor a
      consulate, or it names another Dutch document (a Dutch birth or
      marriage certificate) and nothing ties it to Morocco. Not out of
      scope (transcribing a Dutch marriage is a consular service, getting a
      copy of a Dutch birth certificate is not), but the jurisdiction is
      not known, so no direct answer may be assumed.
    - "consular": everything else, including mixed questions ("Dutch and
      Moroccan passport", "apostille on a Dutch certificate for Morocco")."""
    moroccan = _has(words, MA_ANCHORS)
    if moroccan:
        return "consular"
    dutch = _has(words, NL_QUALIFIERS)
    if (dutch and _has(words, NL_FOREIGN_NOUNS)) or _has(words, NL_ONLY_TERMS):
        return "foreign"
    if dutch or (_has(words, NL_AUTHORITIES) and not _has(words, CONSULATE_WORDS)):
        return "uncertain"
    return "consular"


def detect_consulate(words: Sequence[str]) -> tuple[str | None, frozenset[int]]:
    """The consulate a query names and the positions of the words naming it.
    A word also counts through its Arabic variants (fa-Amsterdam). No name,
    or names of two different consulates, give no consulate: an ambiguous or
    unknown place never becomes a filter."""
    if _has(words, NL_AUTHORITIES):
        # "gemeente amsterdam": the place names the municipality, and a
        # question about a municipality is not tied to a consulate (KB-3.6).
        return None, frozenset()
    forms = [(word, *variants(word)) for word in words]
    found: dict[str, set[int]] = {}
    for phrase, code in CONSULATE_NAMES.items():
        size = len(phrase)
        for start in range(len(words) - size + 1):
            if all(phrase[i] in forms[start + i] for i in range(size)):
                found.setdefault(code, set()).update(range(start, start + size))
    if len(found) != 1:
        return None, frozenset()
    ((code, positions),) = found.items()
    return code, frozenset(positions)


_PLACE_NAMES: frozenset[str] = frozenset(
    phrase[0] for phrase in CONSULATE_NAMES if len(phrase) == 1
)


def _classes(
    words: Sequence[str],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], str | None]:
    code, positions = detect_consulate(words)
    content: list[str] = []
    generic: list[str] = []
    named: list[str] = []
    for index, word in enumerate(words):
        if index in positions:
            named.append(word)
        elif {word, *variants(word)} & (GENERIC_WORDS | NL_QUALIFIERS | _PLACE_NAMES):
            # A consulate's place that did not become the filter (with
            # "gemeente", or two consulates) names no service either.
            generic.append(word)
        elif word not in FUNCTION_WORDS:
            content.append(word)
    return tuple(content), tuple(generic), tuple(named), code


# Words that join two requests into one question ("paspoort en
# identiteitskaart"): and (nl, fr, en), Darija w and bjouj (both), Arabic
# ma3a / together. A glued wa- (wa-la-kart) counts as well, see `coordinated`.
COORDINATORS: frozenset[str] = _folded(
    "en et and bjouj jouj \u0628\u062c\u0648\u062c \u0645\u0639\u0627"
)


def coordinated(prepared: PreparedQuery, terms: Sequence[str]) -> bool:
    """Whether the query asks about two or more domain terms together, so a
    direct match may contain any of them rather than all."""
    if len(terms) < 2:
        return False
    if any(word in COORDINATORS for word in prepared.words):
        return True
    return any(word[0] in _CONJUNCTIONS and arabic_variants(word) for word in terms[1:])


def any_word_tsquery(words: Sequence[str], expansions: Mapping[str, Sequence[str]]) -> TsQuery:
    """Any of the words (each through any alternative), within
    MAX_QUERY_TERMS."""
    if not words:
        return TsQuery()
    return _fit(words, expansions, lambda groups: [[group] for group in groups])


def strict_words(prepared: PreparedQuery) -> tuple[str, ...]:
    """The words every direct match must contain: the content words. Without
    content words the query is about the consulate or the domain itself, so
    the consulate name and the generic words are used; without those either
    (only function words), every word, as before KB-3."""
    if prepared.content:
        return prepared.content
    if prepared.consulate_words or prepared.generic:
        return prepared.consulate_words + prepared.generic
    return prepared.words


def prepare(query: str, ui_lang: str) -> PreparedQuery:
    text = clean(query)
    detected = detect_language(text)
    words = tuple(tokenise(text))
    content, generic, named, consulate = _classes(words)
    return PreparedQuery(
        text=text,
        words=words,
        detected=detected,
        langs=query_langs(ui_lang, detected),
        content=content,
        generic=generic,
        consulate_words=named,
        consulate=consulate,
        scope=jurisdiction(words),
    )


def _alternative(term: str) -> str | None:
    """A term as plain words separated by spaces. The SQL turns it into a
    phrase with `phraseto_tsquery`, so nothing in it is tsquery syntax."""
    words = tokenise(clean(term))
    return " ".join(words) if words else None


# --- Structured queries (KB-3 2b, migration 0004) --------------------------------------
#
# knowledge_search() takes the query as clauses of groups of alternatives:
# a chunk matches when every group of one clause matches through one of
# its alternatives. Grouping is explicit, so "every word, each through any
# alternative" is one clause, not the product of all alternatives that a
# websearch_to_tsquery string needed (in a tsquery `&` binds tighter than
# `|`, and websearch_to_tsquery has no parentheses; found in KB-3).

Group = tuple[str, ...]
Clause = tuple[Group, ...]

# knowledge_search() matches nothing for more terms than this (migration
# 0004, MAX_QUERY_TERMS there): cutting a clause short would drop a
# required group. The builders below drop alternatives, and then weak-pass
# words, until a query fits.
MAX_QUERY_TERMS = 256
# Words used by the weak pass; it needs one clause per word combination.
MAX_WEAK_WORDS = 5


@dataclass(frozen=True)
class TsQuery:
    """OR over `clauses`; a clause is an AND over groups; a group is an OR
    over alternatives (a word or a phrase of plain words)."""

    clauses: tuple[Clause, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.clauses)

    @property
    def size(self) -> int:
        """Terms sent to the database."""
        return sum(len(group) for clause in self.clauses for group in clause)

    def arrays(self) -> tuple[list[str], list[int], list[int]]:
        """The parallel `p_terms`, `p_groups`, `p_clauses` arrays."""
        terms: list[str] = []
        groups: list[int] = []
        clauses: list[int] = []
        number = 0
        for c, clause in enumerate(self.clauses):
            for group in clause:
                number += 1
                for term in group:
                    terms.append(term)
                    groups.append(number)
                    clauses.append(c + 1)
        return terms, groups, clauses


def _query(clauses: Sequence[Sequence[Sequence[str]]]) -> TsQuery:
    return TsQuery(tuple(tuple(tuple(group) for group in clause) for clause in clauses if clause))


def build_tsquery(
    words: Sequence[str],
    expansions: Mapping[str, Sequence[str]] | None = None,
    *,
    match_all: bool = True,
    max_alternatives: int = MAX_ALTERNATIVES,
) -> TsQuery:
    """Each word may be matched by itself or by one of its alternatives.
    With `match_all`, every word is required; otherwise any word or
    alternative is enough. Expansion terms are re-tokenised."""
    groups = [_group(word, expansions or {}, max_alternatives) for word in words]
    if not match_all:
        return _query([[group] for group in groups])
    return _query([groups])


def _group(word: str, expansions: Mapping[str, Sequence[str]], cap: int) -> list[str]:
    """The word and at most `cap` safe alternatives."""
    alternatives = [word]
    for term in expansions.get(word, ()):
        if len(alternatives) > cap:
            break
        alt = _alternative(term)
        if alt and alt not in alternatives:
            alternatives.append(alt)
    return alternatives


# --- KB-3: variants, size limit and the weak pass ---------------------------------


def lookup_words(words: Sequence[str]) -> list[str]:
    """The words and their Arabic variants, for the term-table lookup."""
    found: list[str] = []
    for word in words:
        for form in (word, *variants(word)):
            if form not in found:
                found.append(form)
    return found


def domain_words(words: Sequence[str], keys: Mapping[str, Collection[str]]) -> tuple[str, ...]:
    """The words that the term table knows (directly or through an Arabic
    variant): the ones that name a service or document. `keys` maps a
    looked-up form to the canonical keys that seed it."""
    return tuple(word for word in words if any(keys.get(form) for form in (word, *variants(word))))


def word_keys(words: Sequence[str], keys: Mapping[str, Collection[str]]) -> frozenset[str]:
    """The canonical keys of the words, through their variants too."""
    return frozenset(
        key for word in words for form in (word, *variants(word)) for key in keys.get(form, ())
    )


def with_variants(
    words: Sequence[str], expansions: Mapping[str, Sequence[str]]
) -> dict[str, list[str]]:
    """Alternatives per word: its Arabic variants first, then the terms
    expanded from the word and from each variant."""
    merged: dict[str, list[str]] = {}
    for word in words:
        forms = variants(word)
        alternatives: list[str] = list(forms)
        for form in (word, *forms):
            alternatives.extend(expansions.get(form, ()))
        unique = [a for a in dict.fromkeys(alternatives) if a != word]
        if not {word, *forms} & GENERIC_WORDS:
            # A content word must not be satisfied by a generic one: the
            # trigram expansion turns "consulaire" into "consulaat", which
            # every item contains (KB-3.9, nl-12).
            unique = [a for a in unique if not _only_generic(a)]
        merged[word] = unique
    return merged


def _only_generic(term: str) -> bool:
    """Whether every word of an expansion term is generic or a function word."""
    words = tokenise(clean(term))
    return bool(words) and all(w in GENERIC_WORDS or w in FUNCTION_WORDS for w in words)


def _fit(
    words: Sequence[str],
    expansions: Mapping[str, Sequence[str]],
    clauses_for: Callable[[list[list[str]]], list[list[list[str]]]],
) -> TsQuery:
    """The clauses for `words` within MAX_QUERY_TERMS: drop the last
    alternative of the largest group until it fits, so every word keeps its
    own spelling and the alternatives are shared fairly."""
    groups = [_group(word, expansions, MAX_ALTERNATIVES) for word in words]
    while True:
        query = _query(clauses_for(groups))
        if query.size <= MAX_QUERY_TERMS:
            return query
        largest = max(groups, key=len)
        if len(largest) == 1:
            return TsQuery()
        largest.pop()


def fitted_tsquery(words: Sequence[str], expansions: Mapping[str, Sequence[str]]) -> TsQuery:
    """Every word required (each through any alternative), within
    MAX_QUERY_TERMS. Never cut: a query that cannot fit is empty."""
    if not words:
        return TsQuery()
    return _fit(words, expansions, lambda groups: [groups])


def weak_needed(count: int) -> int:
    """How many of `count` content words a weak match must contain: one of
    two, otherwise two. A single shared word is how the any-word fallback of
    Phase 3 matched every item through common words (KB-1 baseline); two
    distinct content words are the smallest evidence that is not a
    coincidence of one word."""
    return 1 if count <= 2 else 2


def build_weak_tsquery(
    words: Sequence[str],
    expansions: Mapping[str, Sequence[str]],
    *,
    any_of: Sequence[str] = (),
) -> TsQuery:
    """A query that matches text containing at least `weak_needed(n)` of
    the first MAX_WEAK_WORDS words (each through any alternative): an OR
    over every choice of that many words. Empty for fewer than two words:
    one word is the strict pass already.

    `any_of` (KB-3.9): domain terms of the query, each of which is enough on
    its own. A word the term table knows names a service or document, so
    one of them is evidence for a suggestion where one arbitrary word is
    not ("pasfoto eisen marokkaanse identiteitskaart" suggests the identity
    card item)."""
    chosen = list(words[:MAX_WEAK_WORDS])
    while len(chosen) >= 2:
        needed = weak_needed(len(chosen))
        singles = list(dict.fromkeys(w for w in any_of if w in words)) if needed > 1 else []
        ordered = chosen + [w for w in singles if w not in chosen]
        one = {ordered.index(w) for w in singles}

        def clauses(
            groups: list[list[str]], k: int = needed, n: int = len(chosen), one: set[int] = one
        ) -> list[list[list[str]]]:
            # A combination that contains a single-term group is implied by
            # that group's own clause.
            combos = [c for c in combinations(range(n), k) if not one.intersection(c)]
            return [[groups[i] for i in c] for c in combos] + [[groups[i]] for i in sorted(one)]

        query = _fit(ordered, expansions, clauses)
        if query:
            return query
        chosen.pop()
    return TsQuery()
