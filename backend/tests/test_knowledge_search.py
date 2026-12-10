"""Unit tests for the search pipeline (Phase 3 WP C): query preparation and
reranking. No database; the SQL side is in
test_knowledge_search_integration.py."""

from __future__ import annotations

import importlib.util
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from marocassist.knowledge import normalise
from marocassist.knowledge.fts import ChunkHit
from marocassist.knowledge.retrieval import (
    MAX_RESULTS,
    MAX_WEAK_RESULTS,
    about_query,
    freshness,
    rerank,
    score,
)

TODAY = date(2026, 11, 21)
MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "marocassist"
    / "migrations"
    / "versions"
    / "0003_knowledge.py"
)


def _ar(*codes: int) -> str:
    return "".join(chr(c) for c in codes)


JAWAZ = _ar(0x062C, 0x0648, 0x0627, 0x0632)  # passport, plain spelling


# --- Cleaning and tokenising -------------------------------------------------------


def test_arabic_folding_matches_the_sql_normaliser() -> None:
    spec = importlib.util.spec_from_file_location("migration_0003", MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    from_chars, to_chars = module.arabic_translate_args()
    assert from_chars == normalise.ARABIC_FROM + normalise.ARABIC_DELETED
    assert to_chars == normalise.ARABIC_TO


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Diacritics and tatweel removed, alef with hamza unified.
        (_ar(0x062C, 0x064E, 0x0648, 0x0651, 0x0627, 0x0640, 0x0632), JAWAZ),
        (_ar(0x0623, 0x0625, 0x0622), _ar(0x0627, 0x0627, 0x0627)),
        (_ar(0x0663, 0x0660, 0x0660), "300"),
        # Bidi, zero-width and control characters become spaces.
        ("pas\u202espoort\u200b\u0000x", "pas spoort x"),
        # NFKC: full-width letters and ligatures.
        ("\uff50\uff41\uff53 \ufb01n", "pas fin"),
        ("  many   spaces\n\there ", "many spaces here"),
    ],
)
def test_clean(raw: str, expected: str) -> None:
    assert normalise.clean(raw) == expected


def test_clean_caps_the_query() -> None:
    assert len(normalise.clean("a" * 10_000)) == normalise.MAX_QUERY_CHARS


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Paspoort verlengen?", ["paspoort", "verlengen"]),
        ("carte d'identit\u00e9", ["carte", "identit\u00e9"]),
        # websearch operators and quotes are separators, "or" is dropped.
        ('"paspoort" -kosten or prijs', ["paspoort", "kosten", "prijs"]),
        ("paspoort & | ! ( ) :* <-> \\", ["paspoort"]),
        ("a b 7 paspoort paspoort", ["7", "paspoort"]),
        ("", []),
    ],
)
def test_tokenise(text: str, words: list[str]) -> None:
    assert normalise.tokenise(text) == words


def test_tokenise_caps_the_number_of_words() -> None:
    text = " ".join(f"word{n}" for n in range(50))
    assert len(normalise.tokenise(text)) == normalise.MAX_WORDS


# --- Language detection ------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("Hoe kan ik mijn paspoort verlengen?", "nl"),
        ("Comment renouveler mon passeport ?", "fr"),
        ("\u00e9tat civil", "fr"),
        ("How do I renew my passport?", "en"),
        (_ar(0x062A, 0x062C, 0x062F, 0x064A, 0x062F, 0x0020) + JAWAZ, "ar"),
        ("CNIE", None),
        ("123", None),
        ("", None),
    ],
)
def test_detect_language(text: str, lang: str | None) -> None:
    assert normalise.detect_language(text) == lang


def test_query_langs_put_the_ui_language_first() -> None:
    assert normalise.query_langs("nl", "fr") == ("nl", "fr")
    assert normalise.query_langs("fr", "fr") == ("fr",)
    assert normalise.query_langs("fr", None) == ("fr",)
    assert normalise.query_langs("xx", None) == ("nl",)


def test_prepare() -> None:
    prepared = normalise.prepare("Comment renouveler mon passeport ?", "nl")
    assert prepared.detected == "fr"
    assert prepared.langs == ("nl", "fr")
    assert prepared.words == ("comment", "renouveler", "mon", "passeport")


# --- Query building ------------------------------------------------------------------


def _r(query: normalise.TsQuery) -> str:
    """Clauses joined by |, groups by &, alternatives by /."""
    return " | ".join(" & ".join("/".join(g) for g in clause) for clause in query.clauses)


def test_build_tsquery_groups_alternatives_per_word() -> None:
    query = normalise.build_tsquery(
        ["paspoort", "afspraak"], {"paspoort": ["passeport", "jawaz safar"]}
    )
    # Every word must match, each through one of its alternatives: one
    # clause with one group per word (migration 0004, M-K2).
    assert _r(query) == "paspoort/passeport/jawaz safar & afspraak"
    loose = normalise.build_tsquery(["paspoort", "afspraak"], match_all=False)
    assert _r(loose) == "paspoort | afspraak"


def test_query_arrays_number_groups_and_clauses() -> None:
    query = normalise.build_weak_tsquery(["aa", "bb"], {"aa": ["xx"]})
    assert query.arrays() == (["aa", "xx", "bb"], [1, 1, 2], [1, 1, 2])
    strict = normalise.fitted_tsquery(["aa", "bb"], {"aa": ["xx"]})
    assert strict.arrays() == (["aa", "xx", "bb"], [1, 1, 2], [1, 1, 1])
    assert normalise.TsQuery().arrays() == ([], [], [])


def test_build_tsquery_neutralises_hostile_expansions() -> None:
    query = normalise.build_tsquery(["x1"], {"x1": ['ab" or -cd', "<->", "or", "x1"]})
    assert _r(query) == "x1/ab cd"


def test_build_tsquery_caps_alternatives() -> None:
    query = normalise.build_tsquery(["w"], {"w": [f"t{n}" for n in range(20)]})
    assert len(query.clauses[0][0]) == normalise.MAX_ALTERNATIVES + 1


# --- Reranking -----------------------------------------------------------------------


def _hit(
    item: str,
    ordinal: int = 0,
    *,
    rank: float = 1.0,
    status: str = "published",
    due: date = TODAY + timedelta(days=30),
    source_rank: int = 1,
) -> ChunkHit:
    return ChunkHit(item, "nl", ordinal, None, "procedure", status, due, source_rank, rank)


def test_freshness_decays_after_the_review_date_to_a_floor() -> None:
    assert freshness(TODAY, TODAY) == 1.0
    assert freshness(TODAY - timedelta(days=90), TODAY) == pytest.approx(0.5)
    assert freshness(TODAY - timedelta(days=45), TODAY) == pytest.approx(0.75)
    assert freshness(TODAY - timedelta(days=900), TODAY) == 0.5


def test_score_weights_status_freshness_and_source() -> None:
    assert score(_hit("a"), TODAY) == 1.0
    assert score(_hit("a", status="expired"), TODAY) == 0.5
    assert score(_hit("a", source_rank=2), TODAY) == pytest.approx(0.9)
    assert score(_hit("a", source_rank=3), TODAY) == 0.5
    assert score(_hit("a"), TODAY, partial=True) == 0.5


def test_rerank_prefers_full_matches_and_caps_per_item_and_total() -> None:
    strict = [_hit("a", 0, rank=0.4), _hit("a", 1, rank=0.3), _hit("a", 2, rank=0.2)]
    partial = [_hit("b", 0, rank=0.7), _hit("a", 0, rank=0.9)] + [
        _hit(f"c{n}", rank=0.1) for n in range(10)
    ]
    result = rerank(strict, partial, today=TODAY)
    # Two full matches (a/2 is over the per-item cap) and at most
    # MAX_WEAK_RESULTS partial ones (KB-3), so fewer than MAX_RESULTS.
    assert len(result) == 2 + MAX_WEAK_RESULTS < MAX_RESULTS
    assert sum(r.partial for r in result) == MAX_WEAK_RESULTS
    ids = [(r.hit.item_id, r.hit.ordinal) for r in result]
    # Full matches first, even though partial b/0 (0.35) and the partial copy
    # of a/0 (0.45) score higher; a/0 keeps its full-match entry; a/2 is capped.
    assert ids[:3] == [("a", 0), ("a", 1), ("b", 0)]
    assert ("a", 2) not in ids
    assert not result[0].partial
    assert result[0].score == pytest.approx(0.4)


def test_rerank_drops_unknown_statuses_and_respects_the_limit() -> None:
    hits = [_hit("a", status="withdrawn"), _hit("b"), _hit("c", rank=0.5)]
    result = rerank(hits, [], today=TODAY, limit=1)
    assert [r.hit.item_id for r in result] == ["b"]
    assert len(rerank(hits, [], today=TODAY, limit=1000)) == 2


# --- KB-3: word classes, Arabic proclitics, consulate names, weak pass ------------

QUNSULIYA_FA = _ar(0x0641, 0x0627, 0x0644, 0x0642, 0x0646, 0x0635, 0x0644, 0x064A, 0x0629)
AL_QUNSULIYA = _ar(0x0627, 0x0644, 0x0642, 0x0646, 0x0635, 0x0644, 0x064A, 0x0629)
ADOUL = _ar(0x0627, 0x0644, 0x0639, 0x062F, 0x0648, 0x0644)  # al-adoul
LAKART = _ar(0x0644, 0x0627, 0x0643, 0x0627, 0x0631, 0x0637)  # Darija: la carte
BGHIT = _ar(0x0628, 0x063A, 0x064A, 0x062A)  # Darija: I want
NDIR = _ar(0x0646, 0x062F, 0x064A, 0x0631)  # Darija: I do
WA_LAKART = _ar(0x0648) + LAKART
BIL_MAGHRIB = _ar(0x0628, 0x0627, 0x0644, 0x0645, 0x063A, 0x0631, 0x0628)
LIL_QUNSULIYA = _ar(0x0644, 0x0644, 0x0642, 0x0646, 0x0635, 0x0644, 0x064A, 0x0629)
FIN = _ar(0x0641, 0x064A, 0x0646)  # Darija: where
AMSTERDAM_AR = _ar(0x0623, 0x0645, 0x0633, 0x062A, 0x0631, 0x062F, 0x0627, 0x0645)
FA_AMSTERDAM = _ar(0x0641) + AMSTERDAM_AR
UTRECHT_AR = _ar(0x0623, 0x0648, 0x062A, 0x0631, 0x064A, 0x062E, 0x062A)
ROTTERDAM_AR = _ar(0x0631, 0x0648, 0x062A, 0x0631, 0x062F, 0x0627, 0x0645)
DEN_BOSH_AR = _ar(0x062F, 0x0646) + " " + _ar(0x0628, 0x0648, 0x0634)


def _folded(word: str) -> str:
    return normalise.clean(word)


@pytest.mark.parametrize(
    ("query", "content", "generic"),
    [
        ("hoe verleng ik mijn marokkaanse paspoort", ("verleng", "paspoort"), ("marokkaanse",)),
        (
            "renouveler passeport marocain aux Pays-Bas",
            ("renouveler", "passeport"),
            ("marocain", "pays", "bas"),
        ),
        ("how do I renew my passport", ("renew", "passport"), ()),
        ("kifach njadded l passport", ("njadded", "passport"), ()),
        (f"{BGHIT} {NDIR} {LAKART}", (_folded(LAKART),), ()),
        (f"{ADOUL} {QUNSULIYA_FA}", (_folded(ADOUL),), (_folded(QUNSULIYA_FA),)),
    ],
)
def test_function_and_generic_words_do_not_decide_relevance(
    query: str, content: tuple[str, ...], generic: tuple[str, ...]
) -> None:
    prepared = normalise.prepare(query, "nl")
    assert prepared.content == content
    assert prepared.generic == generic
    assert normalise.strict_words(prepared) == content


def test_strict_words_fall_back_when_there_is_no_content_word() -> None:
    about_consulate = normalise.prepare("consulaat rotterdam waar is het", "nl")
    assert about_consulate.content == ()
    assert normalise.strict_words(about_consulate) == ("rotterdam", "consulaat")
    only_function_words = normalise.prepare("hoe wat waar", "nl")
    assert normalise.strict_words(only_function_words) == ("hoe", "wat", "waar")


@pytest.mark.parametrize(
    ("word", "variants"),
    [
        (QUNSULIYA_FA, (AL_QUNSULIYA,)),  # fa + al-
        (WA_LAKART, (LAKART,)),  # wa + word
        (BIL_MAGHRIB, (BIL_MAGHRIB[1:],)),  # bi + al-
        (LIL_QUNSULIYA, (AL_QUNSULIYA,)),  # li + al- written lam-lam
        (FIN, ()),  # three letters: never cut
        (LAKART, ()),  # lam not followed by the article: not a proclitic
        ("paspoort", ()),
    ],
)
def test_arabic_variants_strip_glued_proclitics(word: str, variants: tuple[str, ...]) -> None:
    assert normalise.arabic_variants(word) == variants


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ("adres consulaat amsterdam", "nl-amsterdam"),
        (f"{AL_QUNSULIYA} {FA_AMSTERDAM}", "nl-amsterdam"),
        ("consulat de Rotterdam", "nl-rotterdam"),
        ("consulaat schiedam", "nl-rotterdam"),
        (ROTTERDAM_AR, "nl-rotterdam"),
        ("fin kayn l consulat f utrecht", "nl-utrecht"),
        (UTRECHT_AR, "nl-utrecht"),
        ("openingstijden consulaat den bosch", "nl-den-bosch"),
        ("consulaat 's-Hertogenbosch", "nl-den-bosch"),
        ("consulat de Bois-le-Duc", "nl-den-bosch"),
        (DEN_BOSH_AR, "nl-den-bosch"),
        ("paspoort verlengen", None),  # no place: no filter
        ("consulaat eindhoven", None),  # not a consulate: no filter
        ("den haag ambassade", None),  # "den" alone names nothing
        ("bosch boormachine", None),  # "bosch" alone names nothing
        ("amsterdam of utrecht", None),  # two consulates: ambiguous
    ],
)
def test_a_consulate_is_recognised_only_when_named_unambiguously(
    query: str, code: str | None
) -> None:
    prepared = normalise.prepare(query, "nl")
    assert prepared.consulate == code
    if code is None:
        assert prepared.consulate_words == ()


def test_a_recognised_consulate_name_is_not_a_required_word() -> None:
    prepared = normalise.prepare("adres consulaat amsterdam", "nl")
    assert prepared.consulate_words == ("amsterdam",)
    assert normalise.strict_words(prepared) == ("adres",)


def test_the_weak_pass_needs_one_of_two_or_two_of_more_words() -> None:
    assert not normalise.build_weak_tsquery(["a"], {})
    assert _r(normalise.build_weak_tsquery(["a", "b"], {})) == "a | b"
    # At least two of three: one conjunction per pair.
    assert _r(normalise.build_weak_tsquery(["a", "b", "c"], {})) == "a & b | a & c | b & c"
    four = normalise.build_weak_tsquery(["a", "b", "c", "d"], {})
    assert len(four.clauses) == 6  # six pairs
    assert _r(normalise.build_weak_tsquery(["aa", "bb"], {"aa": ["xx"]})) == "aa/xx | bb"
    assert [normalise.weak_needed(n) for n in (1, 2, 3, 6)] == [1, 1, 2, 2]


def test_the_weak_pass_uses_at_most_max_weak_words() -> None:
    words = [f"w{n}" for n in range(9)]
    terms = normalise.build_weak_tsquery(words, {}).arrays()[0]
    assert "w4" in terms
    assert "w5" not in terms


def test_queries_stay_within_what_the_sql_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    long_terms = {f"word{n}": [f"{'x' * 50}{m}" for m in range(10)] for n in range(5)}
    words = list(long_terms)
    # The real limit (256) is above what twelve words with six alternatives
    # can reach; a small one shows how the builders fit.
    monkeypatch.setattr(normalise, "MAX_QUERY_TERMS", 24)
    strict = normalise.fitted_tsquery(words, long_terms)
    weak = normalise.build_weak_tsquery(words, long_terms)
    assert 0 < strict.size <= 24
    assert 0 < weak.size <= 24
    # Alternatives are dropped before words: every word is still required,
    # by its own spelling first.
    (clause,) = strict.clauses
    assert [group[0] for group in clause] == words


def test_the_weak_pass_neutralises_hostile_expansions() -> None:
    query = normalise.build_weak_tsquery(["aa", "bb"], {"aa": ['xx" | !yy (', "or"]})
    assert _r(query) == "aa/xx yy | bb"
    pair = normalise.build_weak_tsquery(["aa", "bb", "cc"], {"aa": ["a1"]})
    assert _r(pair) == "aa/a1 & bb | aa/a1 & cc | bb & cc"


def test_variants_and_their_expansions_become_alternatives() -> None:
    word = _folded(QUNSULIYA_FA)
    stem = _folded(AL_QUNSULIYA)
    merged = normalise.with_variants([word], {stem: ["consulaat"], word: ["consulat"]})
    assert merged == {word: [stem, "consulat", "consulaat"]}
    assert normalise.lookup_words([word, "paspoort"]) == [word, stem, "paspoort"]


WA_BASBOR = _ar(0x0648, 0x0628, 0x0627, 0x0633, 0x0628, 0x0648, 0x0631)  # wa + basbor
LI_JAWAZ = _ar(0x0644, 0x062C, 0x0648, 0x0627, 0x0632)  # li + jawaz, no article


def test_li_before_a_noun_without_the_article_is_a_proclitic() -> None:
    assert normalise.arabic_variants(LI_JAWAZ) == (LI_JAWAZ[1:],)


def test_domain_words_are_the_words_the_term_table_knows() -> None:
    found = {"paspoort": ["passeport"], _folded(AL_QUNSULIYA): ["consulaat"]}
    words = ["kost", "paspoort", _folded(QUNSULIYA_FA)]
    assert normalise.domain_words(words, found) == ("paspoort", _folded(QUNSULIYA_FA))


@pytest.mark.parametrize(
    ("query", "terms", "expected"),
    [
        ("paspoort en identiteitskaart", ("paspoort", "identiteitskaart"), True),
        ("passeport et cnie", ("passeport", "cnie"), True),
        (f"{LAKART} {WA_BASBOR}", (LAKART, WA_BASBOR), True),  # glued wa-
        ("paspoort verlengen identiteitskaart", ("paspoort", "identiteitskaart"), False),
        ("paspoort en verlengen", ("paspoort",), False),  # one term: nothing to join
    ],
)
def test_coordinated_requests(query: str, terms: tuple[str, ...], expected: bool) -> None:
    prepared = normalise.prepare(query, "nl")
    assert normalise.coordinated(prepared, terms) is expected


def test_any_word_tsquery_needs_one_word_through_any_alternative() -> None:
    query = normalise.any_word_tsquery(["paspoort", "cnie"], {"paspoort": ["passeport"]})
    assert _r(query) == "paspoort/passeport | cnie"
    assert not normalise.any_word_tsquery([], {})


# --- KB-3 part 2 -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("lbasbor", ("basbor",)),
        ("lconsulat", ("consulat",)),
        ("l3doul", ("3doul",)),
        ("lakart", ()),  # a vowel after l: part of the word
        ("loket", ()),
        ("lbs", ()),  # too short
        ("llama", ()),  # l after l is not the article
        ("paspoort", ()),
    ],
)
def test_latin_darija_glued_article_is_a_variant(word: str, expected: tuple[str, ...]) -> None:
    assert normalise.latin_variants(word) == expected


HOLLANDI_AR = _ar(0x0627, 0x0644, 0x0647, 0x0648, 0x0644, 0x0646, 0x062F, 0x064A)  # al-hulandi
JAWAZ = _ar(0x062C, 0x0648, 0x0627, 0x0632)
MAGHRIBI = _ar(0x0627, 0x0644, 0x0645, 0x063A, 0x0631, 0x0628, 0x064A)  # al-maghribi


@pytest.mark.parametrize(
    ("query", "scope"),
    [
        # A Dutch identity document, nationality or consulate: out of scope.
        ("nederlands paspoort verlengen bij gemeente", "foreign"),
        ("nederlandse identiteitskaart aanvragen", "foreign"),
        ("renouvellement passeport n\u00e9erlandais", "foreign"),
        ("dutch passport renewal", "foreign"),
        (f"{JAWAZ} {HOLLANDI_AR}", "foreign"),
        ("nederlandse nationaliteit aanvragen", "foreign"),
        ("nederlands consulaat in casablanca", "foreign"),
        ("digid aanvragen", "foreign"),
        # The municipality, or another Dutch document, and nothing Moroccan:
        # the jurisdiction is not known.
        ("geboorteaangifte bij de gemeente", "uncertain"),
        ("transcrire un mariage civil n\u00e9erlandais", "uncertain"),
        # Anything Moroccan, or a consulate with the municipality: consular.
        ("marokkaans paspoort verlengen", "consular"),
        ("nederlands en marokkaans paspoort", "consular"),
        (f"{JAWAZ} {MAGHRIBI}", "consular"),
        ("apostille nederlandse geboorteakte voor marokko", "consular"),
        ("getrouwd bij de gemeente, huwelijk registreren bij het consulaat", "consular"),
        ("paspoort verlengen", "consular"),
    ],
)
def test_the_jurisdiction_of_a_query(query: str, scope: str) -> None:
    assert normalise.prepare(query, "nl").scope == scope


def test_a_place_named_with_the_municipality_is_not_a_consulate() -> None:
    prepared = normalise.prepare("gemeente amsterdam afspraak paspoort", "nl")
    assert prepared.consulate is None
    assert prepared.consulate_words == ()
    assert "amsterdam" not in prepared.content
    assert prepared.scope == "uncertain"


def test_dutch_qualifiers_and_vague_words_are_not_content_words() -> None:
    prepared = normalise.prepare("apostille nederlandse geboorteakte voor marokko", "nl")
    assert prepared.content == ("apostille", "geboorteakte")
    assert normalise.prepare("welke documenten en papieren", "nl").content == ()


def test_a_content_word_is_not_satisfied_by_a_generic_expansion() -> None:
    merged = normalise.with_variants(
        ["consulaire", "consulaat"],
        {"consulaire": ["consulaat", "consulaire kaart"], "consulaat": ["consulat"]},
    )
    assert merged["consulaire"] == ["consulaire kaart"]
    # A generic word itself keeps its alternatives (it is searched when the
    # query has no content word).
    assert merged["consulaat"] == ["consulat"]


def test_a_domain_term_alone_is_enough_for_a_weak_suggestion() -> None:
    query = normalise.build_weak_tsquery(["a", "b", "c"], {}, any_of=["b"])
    assert _r(query) == "a & c | b"
    # One of two words is already enough: nothing to add.
    assert _r(normalise.build_weak_tsquery(["a", "b"], {}, any_of=["b"])) == "a | b"
    assert not normalise.build_weak_tsquery(["a"], {}, any_of=["a"])


@pytest.mark.parametrize(
    ("query", "terms", "allowed"),
    [
        ("paspoort verlengen", ("paspoort",), True),  # a domain term
        ("vingerafdrukken afspraak", (), True),  # two content words
        ("inschrijven bij het marokkaanse consulaat", (), False),  # one unknown word
        ("consulaat", (), False),  # generic only
        ("documenten", (), False),
        ("adres consulaat amsterdam", (), True),  # a consulate named
        ("geboorteaangifte bij de gemeente", ("geboorteaangifte",), False),  # uncertain
    ],
)
def test_the_evidence_threshold_for_a_direct_match(
    query: str, terms: tuple[str, ...], allowed: bool
) -> None:
    from marocassist.knowledge.retrieval import direct_allowed

    prepared = normalise.prepare(query, "nl")
    assert direct_allowed(prepared, normalise.strict_words(prepared), terms) is allowed


# --- KB-3 2b: mentions versus about (M-K5) ----------------------------------------


def _topic_hit(item: str, *topics: str) -> ChunkHit:
    return replace(_hit(item), topic_keys=topics)


def test_a_hit_whose_topic_disagrees_with_the_query_only_mentions_it() -> None:
    card = _topic_hit("card", "consular_card")
    identity = _topic_hit("id", "national_id")
    unchecked = _topic_hit("faq")  # no topic key the term table knows
    about, mentions = about_query([card, identity, unchecked], frozenset({"consular_card"}))
    assert about == [card, unchecked]
    assert mentions == [identity]


def test_without_domain_terms_every_hit_stays_direct() -> None:
    hits = [_topic_hit("a", "passport"), _topic_hit("b", "birth")]
    assert about_query(hits, frozenset()) == (hits, [])


def test_dotted_topic_keys_agree_with_their_parent() -> None:
    renewal = _topic_hit("r", "passport.renewal")
    parent = _topic_hit("p", "passport")
    other = _topic_hit("o", "passport_photo")
    about, mentions = about_query([renewal, parent, other], frozenset({"passport"}))
    assert about == [renewal, parent]
    assert mentions == [other]
    assert about_query([parent], frozenset({"passport.renewal"})) == ([parent], [])


def test_word_keys_follow_arabic_variants() -> None:
    word = _folded(QUNSULIYA_FA)
    stem = _folded(AL_QUNSULIYA)
    keys = {stem: frozenset({"consulate"}), "paspoort": frozenset({"passport"})}
    assert normalise.word_keys([word, "paspoort", "kost"], keys) == {"consulate", "passport"}
    assert normalise.domain_words([word, "paspoort", "kost"], keys) == (word, "paspoort")
