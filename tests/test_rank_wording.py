"""One wording for taxonomic ranks (Task 2 of the Phase 3a plan)."""

import pytest

from nanometa_live.app.components.organism_components import _rank_to_plain_language
from nanometa_live.app.layouts import main_layout
from nanometa_live.core.taxonomy.ranks import rank_plain_label

pytestmark = pytest.mark.unit

# The map that _rank_to_plain_language held before it delegated.
OLD_MAP = {
    "D": "Domain", "K": "Kingdom", "P": "Phylum", "C": "Class", "O": "Order",
    "F": "Family", "G": "Genus", "S": "Species", "U": "Unclassified",
}


@pytest.mark.parametrize("code,word", [
    ("S", "Species"), ("S1", "Subspecies"), ("S2", "Subspecies"),
    ("S3", "Subspecies"), ("G", "Genus"), ("F", "Family"), ("O", "Order"),
    ("C", "Class"), ("P", "Phylum"), ("K", "Kingdom"), ("D", "Domain"),
    ("U", "Unclassified"),
])
def test_known_codes(code, word):
    assert rank_plain_label(code) == word


def test_unknown_code_is_returned_stripped():
    assert rank_plain_label("R2") == "R2"
    assert rank_plain_label(" R2 ") == "R2"


def test_whitespace_is_stripped():
    assert rank_plain_label(" S1 ") == "Subspecies"


@pytest.mark.parametrize("empty", [None, "", "  "])
def test_empty_gives_empty_string(empty):
    assert rank_plain_label(empty) == ""


@pytest.mark.parametrize("code,word", sorted(OLD_MAP.items()))
def test_every_code_of_the_previous_map_keeps_its_word(code, word):
    assert rank_plain_label(code) == word


@pytest.mark.parametrize("code", sorted(OLD_MAP) + ["S1", "S2", "S3", "R2", ""])
def test_the_card_helper_is_the_same_definition(code):
    assert _rank_to_plain_language(code) == rank_plain_label(code)


def test_the_grid_map_is_generated_from_the_function():
    js = main_layout.RANK_COLUMN_FORMATTER
    assert '"S1": "Subspecies"' in js
    assert '"S3": "Subspecies"' in js
    for code in OLD_MAP:
        assert f'"{code}": "{rank_plain_label(code)}"' in js


def test_the_grid_uses_the_generated_formatter():
    layout = main_layout.create_main_layout()
    assert main_layout.RANK_COLUMN_FORMATTER in repr(layout)
