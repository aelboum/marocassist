"""The prompt of the assistant (Phase 4 WP E; architecture report sections
5.2 and 6).

The system message is a versioned template from `assistant/templates/`
with the fenced evidence pack (`EvidencePack.render`, which escapes every
text). It goes first, so the history window never pushes the evidence out
and the question is always the last turn.

Earlier questions and the question itself are wrapped in a `<question>`
fence and escaped with the evidence escaping, so user text cannot close
the fence or open a new element. Earlier answers are the checked texts the
user saw. History is the last `MAX_HISTORY_TURNS` turns of the same
conversation, at most `MAX_HISTORY_CHARS` characters, whole question and
answer pairs only (decision P4-D8). All of it is redacted already.

A template change is a new file and a new `TEMPLATE_VERSION`, stored with
every answer.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from importlib import resources
from string import Template
from typing import Final

from marocassist.assistant.gateway import Prompt, Turn
from marocassist.knowledge.evidence import EvidencePack, escape
from marocassist.knowledge.output_checks import NO_EVIDENCE

TEMPLATE_VERSION: Final = "answer_v1"
MAX_HISTORY_TURNS: Final = 6
MAX_HISTORY_CHARS: Final = 6000
LANGUAGES: Final = {"nl": "Dutch", "fr": "French", "ar": "Arabic", "en": "English"}


@lru_cache(maxsize=1)
def _template() -> Template:
    path = resources.files("marocassist.assistant").joinpath(f"templates/{TEMPLATE_VERSION}.txt")
    return Template(path.read_text("utf-8"))


def fence(text: str) -> str:
    return f"<question>{escape(text)}</question>"


def trim_history(pairs: Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
    """The most recent (question, answer) pairs, oldest first, within the
    turn and character limits."""
    kept: list[tuple[str, str]] = []
    chars = 0
    for question, answer in reversed(pairs):
        chars += len(question) + len(answer)
        if 2 * (len(kept) + 1) > MAX_HISTORY_TURNS or chars > MAX_HISTORY_CHARS:
            break
        kept.append((question, answer))
    return kept[::-1]


def render(pack: EvidencePack, *, question: str, history: Sequence[tuple[str, str]] = ()) -> Prompt:
    """`question` and `history` must be redacted already; `history` is
    (question, shown answer) pairs, oldest first."""
    lang = pack.lang if pack.lang in LANGUAGES else "nl"
    system = _template().substitute(
        language=LANGUAGES[lang], no_evidence=NO_EVIDENCE[lang], evidence=pack.render()
    )
    turns: list[Turn] = []
    for earlier, answer in trim_history(history):
        # Earlier answers are escaped too: a checked answer may still hold a
        # fence token (code security review P4-R6).
        turns += [Turn("user", fence(earlier)), Turn("assistant", escape(answer))]
    turns.append(Turn("user", fence(question)))
    return Prompt(system=system, turns=tuple(turns), template_version=TEMPLATE_VERSION)
