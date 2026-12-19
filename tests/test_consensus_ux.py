"""Unit tests for the Consensus sub-tab's Dash rendering (``consensus_helpers``).

Since plan 3f Task 8 the helpers render the consensus view
(``viewmodels/validation_consensus``) that ``load_consensus_data`` stores:
the selector, the statistics and the empty state decide nothing themselves.
"""

import json

import pytest

from nanometa_live.app.tabs.consensus_helpers import (
    consensus_empty_state,
    consensus_selector,
    consensus_stats,
    consensus_store,
)
from nanometa_live.viewmodels.validation_consensus import (
    LEVEL_NEUTRAL,
    NO_CONSENSUS_WARNING,
    ConsensusRow,
    ConsensusView,
)
from nanometa_live.viewmodels.validation_texts import ReadGroup

pytestmark = pytest.mark.unit


def _row(sample="barcode05", taxid=263, has_sequence=True, species="F. tularensis"):
    badges = () if not has_sequence else (
        ("Consensus length", "428 bp", LEVEL_NEUTRAL),
        ("Covered region", "435-863", LEVEL_NEUTRAL))
    return ConsensusRow(
        key=f"{sample}|{taxid}", sample_id=sample, taxid=taxid, species=species,
        label=f"{species} (taxid {taxid})" + ("" if has_sequence else " - no consensus"),
        has_sequence=has_sequence,
        warning=None if has_sequence else NO_CONSENSUS_WARNING, badges=badges,
        caption="Aligned to chr." if has_sequence else "", caution_text=None)


def _store(*rows):
    groups = []
    for sample in dict.fromkeys(r.sample_id for r in rows):
        n = sum(r.sample_id == sample for r in rows)
        groups.append(ReadGroup(sample, n, f"-- {sample} ({n} species) --",
                                f"{sample} ({n} species)"))
    view = ConsensusView(
        state="ok", message="", diagnosis=None, sample="All Samples",
        consensus_state="results" if rows else "not_generated",
        consensus_title=None if rows else "No Consensus Sequences",
        consensus_message=None if rows else "None generated.", rows=tuple(rows),
        groups=tuple(groups),
        default_key=next((r.key for r in rows if r.has_sequence),
                         rows[0].key if rows else None))
    return json.loads(json.dumps(consensus_store(view, "/results", None)))


def test_selector_groups_and_keys():
    opts, value = consensus_selector(
        _store(_row(), _row("barcode06", 562, species="E. coli")), None)
    assert len([o for o in opts if o.get("disabled")]) == 2
    assert value == "barcode05|263"


def test_selector_preserves_valid_selection():
    _, value = consensus_selector(_store(_row(), _row("barcode06", 562)), "barcode06|562")
    assert value == "barcode06|562"


def test_selector_marks_no_consensus_and_defaults_to_a_sequence():
    opts, value = consensus_selector(
        _store(_row(has_sequence=False), _row("barcode05", 562)), None)
    labels = [o["label"] for o in opts if not o.get("disabled")]
    assert "no consensus" in labels[0]
    assert value == "barcode05|562"


def test_selector_empty():
    assert consensus_selector(_store(), None) == ([], None)
    assert consensus_selector(None, None) == ([], None)


def test_stats_badges_render_span():
    rendered = str(consensus_stats("barcode05|263", _store(_row())))
    assert "428 bp" in rendered and "435-863" in rendered


def test_stats_badges_no_consensus_warns():
    rendered = str(consensus_stats("barcode05|263", _store(_row(has_sequence=False))))
    assert NO_CONSENSUS_WARNING in rendered


def test_stats_badges_empty_selection():
    assert consensus_stats(None, _store(_row())) == ""
    assert consensus_stats("nope|1", _store(_row())) == ""


def test_empty_state_states_the_views_cause():
    style, controls, children = consensus_empty_state(_store())
    assert style["display"] == "block" and controls["display"] == "none"
    assert "None generated." in str(children)
    style, controls, _children = consensus_empty_state(_store(_row()))
    assert style["display"] == "none" and controls["display"] == "block"
