"""Redaction of questions (Phase 4 WP D): a canary corpus in four
languages that must not survive, and a corpus of ordinary questions (fees,
appointment dates, years) that must come back unchanged."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from marocassist.assistant.redact import PLACEHOLDERS, redact

CORPUS: dict[str, Any] = json.loads(
    (Path(__file__).parent / "fixtures" / "assistant" / "redaction_corpus.json").read_text(
        encoding="utf-8"
    )
)


@pytest.mark.parametrize("case", CORPUS["canaries"], ids=lambda c: f"{c['lang']}-{c['kind']}")
def test_no_canary_survives(case: dict[str, str]) -> None:
    result = redact(case["text"], case["lang"])
    assert case["canary"] not in result.text
    assert case["kind"] in result.kinds
    assert PLACEHOLDERS[case["lang"]][case["kind"]] in result.text


@pytest.mark.parametrize("case", CORPUS["keep"], ids=lambda c: f"{c['lang']}-{c['text'][:24]}")
def test_ordinary_questions_are_unchanged(case: dict[str, str]) -> None:
    result = redact(case["text"], case["lang"])
    assert result.text == case["text"]
    assert result.kinds == ()


def test_corpus_covers_every_kind_and_language() -> None:
    kinds = {c["kind"] for c in CORPUS["canaries"]}
    assert kinds == set(PLACEHOLDERS["nl"])
    assert {c["lang"] for c in CORPUS["canaries"]} == set(PLACEHOLDERS)
    assert {c["lang"] for c in CORPUS["keep"]} == set(PLACEHOLDERS)


def test_checksums_keep_look_alikes() -> None:
    # Fails mod-97, Luhn and the eleven-test respectively.
    for text in ("NL92 ABNA 0417 1643 00", "4111 1111 1111 1112", "111222334"):
        result = redact(f"code {text}", "en")
        assert "iban" not in result.kinds
        assert "card" not in result.kinds
        assert "bsn" not in result.kinds


def test_kinds_are_sorted_and_unique() -> None:
    result = redact("a@example.invalid b@example.invalid 0612345678", "nl")
    assert result.kinds == ("email", "phone")
    assert result.text.count("[e-mail]") == 2


def test_every_language_has_every_placeholder() -> None:
    assert all(set(p) == set(PLACEHOLDERS["nl"]) for p in PLACEHOLDERS.values())


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("bel 0612\u200b345678", "phone"),
        ("mail john\u200d@example.invalid", "email"),
        ("iban NL91\u2060ABNA0417164300", "iban"),
        ("bel 06\u202e12345678", "phone"),
        ("bel 06\x0012345678", "phone"),
    ],
)
def test_invisible_characters_do_not_hide_identifiers(text: str, kind: str) -> None:
    # Code security review P4-R1: a zero-width or control character inside
    # an identifier hid it from every pattern.
    result = redact(text, "nl")
    assert kind in result.kinds
    assert not any(ch.isdigit() for ch in result.text.split()[-1])


def test_line_breaks_survive_redaction() -> None:
    assert redact("eerste regel\ntweede\tregel", "nl").text == "eerste regel\ntweede\tregel"
