"""The Watchlist page's choices are the values the watchlist service takes.

The edit dialog offers the organism types, threat levels and safety levels
as fixed lists in `frontend/src/watchlist/words.ts` (``ORGANISM_TYPE_OPTIONS``,
``THREAT_OPTIONS``, ``BSL_OPTIONS``), because Dash builds them in its layout
and the API does not send them. This test holds each list's values, in
order, to the Python definition, so a type or level added on one side and
not the other fails here.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

import pytest

from nanometa_live.api.models.watchlist import WatchlistThreatLevel
from nanometa_live.core.watchlist.watchlist_manager import ORGANISM_TYPES

WORDS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "watchlist" / "words.ts"


def option_values(name: str, path: Path = WORDS) -> list[str]:
    """The first element of each pair of the constant ``name``."""
    source = path.read_text(encoding="utf-8")
    m = re.search(rf"export const {name} = \[(.*?)\] as const", source, re.S)
    assert m is not None, f"{name} is not in {path}"
    return re.findall(r"\[\s*'([^']*)'\s*,", m.group(1))


def test_organism_types_are_the_managers():
    assert option_values("ORGANISM_TYPE_OPTIONS") == list(ORGANISM_TYPES)


def test_threat_levels_are_the_ones_an_entry_holds():
    assert option_values("THREAT_OPTIONS") == list(get_args(WatchlistThreatLevel))


def test_safety_levels_are_none_and_one_to_four():
    assert option_values("BSL_OPTIONS") == ["", "1", "2", "3", "4"]


def test_the_reader_fails_on_a_missing_constant(tmp_path):
    other = tmp_path / "words.ts"
    other.write_text("export const OTHER = [['a', 'A']] as const\n", encoding="utf-8")
    assert option_values("OTHER", other) == ["a"]
    with pytest.raises(AssertionError):
        option_values("THREAT_OPTIONS", other)
