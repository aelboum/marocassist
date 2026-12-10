"""Builds the KB-1b evaluation corpus: the Phase 3 evaluation fixtures
(tests/fixtures/knowledge/eval) plus the synthetic overlay in
tests/fixtures/knowledge/eval_extra.

The overlay is TEST DATA ONLY: fictional items for the services and
consulates the Phase 3 corpus lacks (divorce and civil status, nationality,
legalisation, attestations, death; Amsterdam, Utrecht, Den Bosch). It is not
a content root of its own (no manifest or sources), so `knowledge check` or
`knowledge publish` cannot load it by mistake; only this helper combines it
with `eval/` in a temporary directory. `eval/` itself and the 35-question CI
gate that uses it stay unchanged."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures" / "knowledge"
BASE = FIXTURES / "eval"
EXTRA = FIXTURES / "eval_extra"
GOLDEN_150 = FIXTURES / "golden_150.json"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: Any) -> None:
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def build_corpus(target: Path) -> Path:
    """Write the combined corpus to `target` (a new directory) and return it."""
    shutil.copytree(BASE, target)
    for item in sorted((EXTRA / "items").glob("*.json")):
        destination = target / "items" / item.name
        if destination.exists():
            raise ValueError(f"overlay item {item.name} would replace a base item")
        shutil.copyfile(item, destination)
    consulates = _read(target / "consulates.json")
    known = {c["code"] for c in consulates}
    added = [c for c in _read(EXTRA / "consulates.json") if c["code"] not in known]
    _write(target / "consulates.json", consulates + added)
    terms = _read(target / "terms.json")
    terms["terms"] = terms["terms"] + _read(EXTRA / "terms.json")["terms"]
    _write(target / "terms.json", terms)
    return target
