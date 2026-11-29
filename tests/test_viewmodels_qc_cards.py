"""The QC tab's two quality cards as plain views (plan 3c, Task 2).

The Base Quality and Read Statistics cards decided their bands, words and
fallbacks inside the Dash component builders. ``viewmodels/qc_cards.py``
now decides them for Dash and the API alike. The oracle below compares the
views with what today's Dash callbacks render for the same measurements.

The expected side of the oracle is kept apart (``dash_base_card`` and
``dash_read_card``): each runs today's callback with its loaders replaced
by the case's measurements and extracts the visible texts and the level
each colour stands for. When the Dash builders are re-signed (Task 10),
these two helpers are replaced by the values they record here.

Two parts of C7 are deliberate differences and excluded from the oracle:
the N50 word in amplicon mode, which Dash takes from the whole-genome bands
while its colour uses the amplicon bands
(``test_amplicon_bands_and_words_agree``), and the Base Quality card's
accent, which Dash judges against fixed 30/45 bands in both modes while
the card's own levels use each mode's Q20 and Q30 bands
(``test_the_accent_follows_the_cards_own_bands``). C13, a card states one
source, has no oracle case (``test_a_card_states_one_source``).
"""
import dataclasses
import itertools
import json
import math
from contextlib import ExitStack
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from dash import dcc

from nanometa_live.app.tabs import qc_tab as qc_mod
from nanometa_live.app.tabs.qc_tab import register_qc_callbacks
from nanometa_live.core.utils.qc_loaders import summarize_seqkit_rows
from nanometa_live.viewmodels.dashboard import NO_VALUE_TEXT
from nanometa_live.viewmodels.qc_inputs import QcInputs
from nanometa_live.viewmodels.qc_cards import (
    LEVEL_FAIR,
    LEVEL_GOOD,
    LEVEL_NOT_MEASURED,
    LEVEL_POOR,
    N50_BANDS,
    Q20_BANDS,
    Q30_BANDS,
    base_quality_view,
    gc_band,
    n50_band,
    q20_band,
    q30_band,
    read_statistics_view,
)
from dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.unit

AMPLICON_CONFIG = {"chopper_minlength": 200}
LONG_READ_CONFIG = {"chopper_minlength": 1000}


# --------------------------------------------------------------------------- #
# measurements
# --------------------------------------------------------------------------- #

def fastp_payload(*, reads=1000, bases=1_300_000, before_reads=1200,
                  before_bases=1_440_000, q20=None, q30=None, gc=0.48,
                  curve=None):
    """A reduced fastp payload; q20/q30 are fractions of the kept bases."""
    after = {"total_reads": reads, "total_bases": bases}
    if q20 is not None:
        after["q20_bases"] = int(bases * q20)
    if q30 is not None:
        after["q30_bases"] = int(bases * q30)
    if gc is not None:
        after["gc_content"] = gc
    payload = {"summary": {
        "before_filtering": {"total_reads": before_reads,
                             "total_bases": before_bases},
        "after_filtering": after}}
    if curve is not None:
        payload["read1_after_filtering"] = {"quality_curves": {"mean": curve}}
    return payload


def seqkit_rows(*rows, quality=True):
    """SeqKit stats rows: each (num_seqs, sum_len, n50, q20, q30, gc)."""
    records = []
    for i, (num, total, n50, q20, q30, gc) in enumerate(rows):
        rec = {"file": f"barcode{i + 1:02d}.chopped.fastq.gz",
               "num_seqs": num, "sum_len": total, "min_len": 100,
               "avg_len": total / num, "max_len": 9000, "N50": n50,
               "GC(%)": gc, "AvgQual": 14.0}
        if quality:
            rec["Q20(%)"] = q20
            rec["Q30(%)"] = q30
        records.append(rec)
    return pd.DataFrame(records)


def curve(n):
    return [10.0 + (i % 25) for i in range(n)]


@dataclasses.dataclass
class Case:
    name: str
    fastp: tuple = ()
    seqkit: object = None          # a DataFrame, or None for no SeqKit row
    classified: object = None
    unclassified: object = None
    amplicon: bool = False

    def inputs(self):
        seqkit = None
        if self.seqkit is not None and not self.seqkit.empty:
            seqkit = summarize_seqkit_rows(self.seqkit)
        return QcInputs(fastp_payloads=tuple(self.fastp), seqkit=seqkit,
                        classified=self.classified,
                        unclassified=self.unclassified)


CASES = [
    Case("fastp_q_curve200",
         fastp=(fastp_payload(q20=0.82, q30=0.61, curve=curve(200)),)),
    Case("fastp_no_q_curve10",
         fastp=(fastp_payload(curve=curve(10)),)),
    Case("fastp_two_amplicon",
         fastp=(fastp_payload(q20=0.35, q30=0.15, bases=400_000, reads=1000,
                              before_bases=500_000, before_reads=1100),
                fastp_payload(q20=0.45, q30=0.30, bases=600_000, reads=1500,
                              before_bases=700_000, before_reads=1600,
                              curve=curve(40))),
         amplicon=True),
    Case("fastp_poor_long_read",
         fastp=(fastp_payload(q20=0.40, q30=0.20, gc=0.70),)),
    Case("fastp_fair_long_read",
         fastp=(fastp_payload(q20=0.55, q30=0.30, gc=0.38),)),
    Case("fastp_change_under_one_bp",
         fastp=(fastp_payload(reads=1000, bases=1_300_000, before_reads=1000,
                              before_bases=1_300_500, q20=0.9, q30=0.8),)),
    Case("fastp_no_gc", fastp=(fastp_payload(q20=0.9, q30=0.8, gc=None),)),
    Case("fastp_large_bases",
         fastp=(fastp_payload(reads=900_000, bases=2_400_000_000,
                              before_reads=1_000_000,
                              before_bases=2_500_000_000,
                              q20=0.7, q30=0.5),)),
    Case("seqkit_single_long_read",
         seqkit=seqkit_rows((100, 150_000, 2500, 80.0, 60.0, 49.0)),
         classified=60, unclassified=40),
    Case("seqkit_single_short_n50",
         seqkit=seqkit_rows((100, 60_000, 700, 55.0, 30.0, 33.0)),
         classified=10, unclassified=5),
    Case("seqkit_single_fair_n50",
         seqkit=seqkit_rows((100, 160_000, 1500, 52.0, 28.0, 62.0))),
    Case("seqkit_pooled_mismatch_amplicon",
         seqkit=seqkit_rows((100, 30_000, 300, 45.0, 20.0, 50.0),
                            (300, 90_000, 320, 35.0, 12.0, 52.0)),
         classified=150, unclassified=50, amplicon=True),
    Case("seqkit_single_amplicon_short",
         seqkit=seqkit_rows((100, 15_000, 50, 15.0, 5.0, 64.0)),
         amplicon=True),
    Case("seqkit_single_amplicon_n50_150",
         seqkit=seqkit_rows((100, 15_000, 150, 30.0, 18.0, 36.0)),
         amplicon=True),
    Case("seqkit_without_quality_columns",
         seqkit=seqkit_rows((100, 150_000, 2100, None, None, 50.0),
                            quality=False)),
    Case("seqkit_long_reads_k_format",
         seqkit=seqkit_rows((10, 150_000, 18_000, 90.0, 70.0, 40.0)),
         classified=10, unclassified=0),
    Case("fastp_zero_bases_then_seqkit",
         fastp=(fastp_payload(reads=0, bases=0, before_reads=0,
                              before_bases=0),),
         seqkit=seqkit_rows((100, 150_000, 2500, 80.0, 60.0, 49.0))),
    Case("nothing"),
    Case("fastp_zero_bases_no_seqkit",
         fastp=(fastp_payload(reads=0, bases=0, before_reads=0,
                              before_bases=0),)),
]


# --------------------------------------------------------------------------- #
# the expected side: today's Dash callbacks
# --------------------------------------------------------------------------- #

#: The colour each Dash band uses, by the level it stands for.
_BAND_COLOURS = {"#dc3545": LEVEL_POOR, "#ffc107": LEVEL_FAIR,
                 "#28a745": LEVEL_GOOD, "#6c757d": LEVEL_NOT_MEASURED}
_ACCENT_COLOURS = {"#721c24": LEVEL_POOR, "#664d03": LEVEL_FAIR,
                   "#155724": LEVEL_GOOD, "#6c757d": LEVEL_NOT_MEASURED}
#: Dash's marks for a value that was not measured.
_DASH_NO_VALUE = {"—", "N/A"}


@pytest.fixture(scope="module")
def qc_app():
    return make_callback_app(register_qc_callbacks)


@pytest.fixture(scope="module")
def results_dir(tmp_path_factory):
    root = tmp_path_factory.mktemp("qc_cards")
    (root / "fastp").mkdir()
    return str(root)


_calls = itertools.count()


def _run_callback(qc_app, results_dir, output_id, case):
    """Today's card callback over the case's measurements."""
    def kraken_total(_main_dir, _sample):
        if case.classified is None or case.unclassified is None:
            return 0
        return case.classified + case.unclassified

    seqkit_df = case.seqkit if case.seqkit is not None else pd.DataFrame()
    fake_ctx = MagicMock(triggered_id="results-fingerprint",
                         triggered=[{"prop_id": "results-fingerprint.data"}])
    config = AMPLICON_CONFIG if case.amplicon else LONG_READ_CONFIG
    fn = get_callback_fn(qc_app, output_id)
    with ExitStack() as stack:
        stack.enter_context(patch.object(qc_mod, "ctx", fake_ctx))
        stack.enter_context(patch.object(
            qc_mod, "resolve_outdir_for_fingerprint",
            lambda _config: results_dir))
        stack.enter_context(patch.object(
            qc_mod, "load_fastp_card_payloads",
            lambda _d, _s: [dict(p) for p in case.fastp]))
        stack.enter_context(patch.object(
            qc_mod, "load_seqkit_stats", lambda _d, _s: seqkit_df.copy()))
        stack.enter_context(patch.object(qc_mod, "_kraken_total", kraken_total))
        return fn(f"fp-{next(_calls)}", "All Samples", 0, "qc-tab", config, {})


def _find(component, class_name):
    if getattr(component, "className", None) == class_name:
        return component
    children = getattr(component, "children", None)
    if isinstance(children, (list, tuple)):
        for child in children:
            found = _find(child, class_name)
            if found is not None:
                return found
    elif children is not None and not isinstance(children, str):
        return _find(children, class_name)
    return None


def _read_set(output, card):
    """(caption, mismatch) under a card, or None without a caption."""
    if output is card:
        return None
    lines = output.children[1:]
    caption = lines[0].children
    mismatch = lines[1].children if len(lines) > 1 else None
    return caption, mismatch


def _value(text):
    return NO_VALUE_TEXT if text in _DASH_NO_VALUE else text


def _q_column(column):
    span = column.children[1].children[1]
    label = column.children[3].children
    return (_value(span.children), _BAND_COLOURS[span.style["color"]], label)


def dash_base_card(qc_app, results_dir, case):
    """Texts and levels of today's Base Quality card; None: empty state."""
    output = _run_callback(qc_app, results_dir,
                           "base-quality-card-container", case)
    card = _find(output, "base-quality-card")
    if card is None:
        assert "No Quality Data" in str(output)
        return None
    metrics = card.children[1].children
    bases = metrics[4].children
    spark = card.children[2]
    curve_values, note = (), None
    if spark is not None:
        graph = spark.children[-1]
        if isinstance(graph, dcc.Graph):
            curve_values = tuple(graph.figure.data[0].y)
        else:
            note = graph.children[1].children
    return {
        "q20": _q_column(metrics[0]),
        "q30": _q_column(metrics[2]),
        "accent": _ACCENT_COLOURS[card.style["borderLeft"].split()[-1]],
        "total_bases_text": bases[1].children[0].children,
        "total_bases_detail": bases[2].children,
        "curve": curve_values,
        "curve_note": note,
        "read_set": _read_set(output, card),
    }


def _banded_column(column):
    value = column.children[1].children
    text = value[1].children
    if value[2] is not None:
        text += value[2].children
    label = column.children[2]
    colour = value[1].style["color"]
    return (_value(text), _BAND_COLOURS[colour], label.children)


def dash_read_card(qc_app, results_dir, case):
    """Texts and levels of today's Read Statistics card; None: empty state."""
    output = _run_callback(qc_app, results_dir,
                           "read-statistics-card-container", case)
    card = _find(output, "read-statistics-card")
    if card is None:
        assert "No Read Statistics" in str(output)
        return None
    metrics = card.children[1].children
    mean = metrics[0].children
    under = mean[2]
    change = detail = None
    if under.children and isinstance(under.children, list):
        icon, small = under.children
        direction = "up" if "arrow-up" in icon.className else "down"
        change = (small.children.strip(), direction)
    else:
        detail = under.children
    gc_value = metrics[4].children[1].children[1]
    return {
        "mean_length_text": mean[1].children[0].children + mean[1].children[1].children,
        "mean_length_detail": detail,
        "change": change,
        "n50": _banded_column(metrics[2]),
        "gc": (_value(gc_value.children), _BAND_COLOURS[gc_value.style["color"]],
               metrics[4].children[2].children),
        "read_set": _read_set(output, card),
    }


def dash_bands(*, q20, q30, n50, gc, amplicon):
    """(text, level, word) of each band as today's two card builders render
    them for the given values."""
    from nanometa_live.app.components.organism_components import (
        BaseQualityCard, ReadStatisticsCard)
    base = BaseQualityCard(q20_rate=q20, q30_rate=q30, total_bases=1000,
                           source="seqkit", amplicon_mode=amplicon)
    read = ReadStatisticsCard(mean_length=1000.0, n50=n50, gc_content=gc,
                              source="seqkit", amplicon_mode=amplicon)
    base_metrics = base.children[1].children
    read_metrics = read.children[1].children
    gc_value = read_metrics[4].children[1].children[1]
    return {
        "q20": _q_column(base_metrics[0]),
        "q30": _q_column(base_metrics[2]),
        "n50": _banded_column(read_metrics[2]),
        "gc": (_value(gc_value.children), _BAND_COLOURS[gc_value.style["color"]],
               read_metrics[4].children[2].children),
    }


#: Dash's thresholds, written out here rather than read from the view, so
#: that the sweep below tests the view's bands against Dash and not
#: against themselves.
_DASH_THRESHOLDS = {
    "q20": {False: (50, 65), True: (20, 40)},
    "q30": {False: (25, 45), True: (10, 25)},
    "n50": {False: (1000, 2000), True: (100, 200)},
    "gc": {False: (35, 40, 60, 65), True: (35, 40, 60, 65)},
}


# --------------------------------------------------------------------------- #
# the views, projected to the same shape
# --------------------------------------------------------------------------- #

def _banded(b):
    return (b.text, b.level, b.label)


def _note(note):
    return None if note is None else (note.caption, note.mismatch)


def view_base_card(view):
    if view is None:
        return None
    return {
        "q20": _banded(view.q20), "q30": _banded(view.q30),
        "accent": view.accent,
        "total_bases_text": view.total_bases_text,
        "total_bases_detail": view.total_bases_detail,
        "curve": view.curve, "curve_note": view.curve_note,
        "read_set": _note(view.read_set),
    }


def view_read_card(view):
    if view is None:
        return None
    change = None
    if view.length_change_text is not None:
        change = (view.length_change_text,
                  "up" if view.length_change_pct > 0 else "down")
    return {
        "mean_length_text": view.mean_length_text,
        "mean_length_detail": None if change else view.mean_length_detail,
        "change": change,
        "n50": _banded(view.n50), "gc": _banded(view.gc),
        "read_set": _note(view.read_set),
    }


#: The cases where Dash's accent differs from the view's (C7, the accent
#: part); in every other case the two are compared and equal.
_ACCENT_DIFFERS = {"fastp_two_amplicon", "seqkit_single_fair_n50",
                   "seqkit_pooled_mismatch_amplicon",
                   "seqkit_single_amplicon_n50_150"}
_WORST_FIRST = [LEVEL_POOR, LEVEL_FAIR, LEVEL_GOOD]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_base_quality_view_matches_dash(qc_app, results_dir, case):
    expected = dash_base_card(qc_app, results_dir, case)
    actual = view_base_card(base_quality_view(case.inputs(),
                                              amplicon=case.amplicon))
    if case.name in _ACCENT_DIFFERS:
        # C7: Dash's accent takes the lower rate against fixed 30/45 bands
        # in both modes, so in these cases it disagrees with the card's own
        # Q20/Q30 levels (which are still compared). The view's accent is
        # the worse of those levels (test_the_accent_follows_the_cards_own_bands).
        assert expected["accent"] != actual["accent"]
        worse = min(actual["q20"][1], actual["q30"][1], key=_WORST_FIRST.index)
        assert actual["accent"] == worse
        del expected["accent"], actual["accent"]
    assert actual == expected


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_read_statistics_view_matches_dash(qc_app, results_dir, case):
    expected = dash_read_card(qc_app, results_dir, case)
    actual = view_read_card(read_statistics_view(case.inputs(),
                                                 amplicon=case.amplicon))
    if case.amplicon and expected is not None:
        # C7: Dash's N50 word follows the whole-genome bands here.
        expected["n50"] = expected["n50"][:2]
        actual["n50"] = actual["n50"][:2]
    assert actual == expected


@pytest.mark.parametrize("amplicon", [False, True])
@pytest.mark.parametrize("name", ["q20", "q30", "n50", "gc"])
def test_bands_match_dash_at_every_threshold(name, amplicon):
    """Each of Dash's thresholds, at it and one step on each side, in both
    modes: the view's text, level and word equal the card's (the N50 word
    in amplicon mode excepted, C7)."""
    step = 1 if name == "n50" else 0.01
    values = sorted({t + d for t in _DASH_THRESHOLDS[name][amplicon]
                     for d in (-step, 0, step)} | {0})
    defaults = {"q20": 70.0, "q30": 50.0, "n50": 2500, "gc": 50.0}
    for value in values:
        given = dict(defaults, **{name: value})
        expected = dash_bands(amplicon=amplicon, **given)[name]
        view = {"q20": lambda v: q20_band(v, amplicon),
                "q30": lambda v: q30_band(v, amplicon),
                "n50": lambda v: n50_band(v, amplicon),
                "gc": gc_band}[name](value)
        actual = _banded(view)
        if name == "n50" and amplicon:
            expected, actual = expected[:2], actual[:2]
        assert actual == expected, (name, amplicon, value)


def test_the_oracle_covers_what_it_claims():
    """Fastp with and without Q fields, SeqKit pooled, curves of 10 and 200,
    amplicon on and off, every level of every band."""
    names = {c.name for c in CASES}
    assert {"fastp_q_curve200", "fastp_no_q_curve10",
            "seqkit_pooled_mismatch_amplicon"} <= names
    levels = set()
    for c in CASES:
        base = base_quality_view(c.inputs(), amplicon=c.amplicon)
        read = read_statistics_view(c.inputs(), amplicon=c.amplicon)
        for b in ([base.q20, base.q30] if base else []) + (
                [read.n50, read.gc] if read else []):
            levels.add(b.level)
    assert levels == {LEVEL_GOOD, LEVEL_FAIR, LEVEL_POOR, LEVEL_NOT_MEASURED}
    assert {c.amplicon for c in CASES} == {True, False}


# --------------------------------------------------------------------------- #
# rules
# --------------------------------------------------------------------------- #

_BANDS = [("q20", q20_band, Q20_BANDS), ("q30", q30_band, Q30_BANDS),
          ("n50", n50_band, N50_BANDS)]


@pytest.mark.parametrize("amplicon", [False, True])
@pytest.mark.parametrize("name, band, table", _BANDS, ids=[b[0] for b in _BANDS])
def test_amplicon_bands_and_words_agree(name, band, table, amplicon):
    """C7 and Review Focus 4: at each threshold, on both sides, the level and
    the word change together, and each level has one word in both modes."""
    poor_below, fair_below = table[amplicon]
    step = 1 if name == "n50" else 0.01
    words = {}
    for threshold, below, above in ((poor_below, LEVEL_POOR, LEVEL_FAIR),
                                    (fair_below, LEVEL_FAIR, LEVEL_GOOD)):
        low, high = band(threshold - step, amplicon), band(threshold, amplicon)
        assert (low.level, high.level) == (below, above)
        assert low.label != high.label, f"{name} word unchanged at {threshold}"
        for b in (low, high):
            words.setdefault(b.level, set()).add(b.label)
    assert all(len(w) == 1 for w in words.values()), words
    other = {lvl: band(v, not amplicon).label for lvl, v in (
        (LEVEL_POOR, 0), (LEVEL_GOOD, 1e9))}
    assert words[LEVEL_POOR] == {other[LEVEL_POOR]}
    assert words[LEVEL_GOOD] == {other[LEVEL_GOOD]}


@pytest.mark.parametrize("name, band, table", _BANDS, ids=[b[0] for b in _BANDS])
def test_amplicon_bands_relax(name, band, table):
    assert table[True][0] < table[False][0]
    assert table[True][1] < table[False][1]
    value = table[False][1] - (1 if name == "n50" else 0.01)
    assert band(value, False).level == LEVEL_FAIR
    assert band(value, True).level == LEVEL_GOOD


def test_not_recorded_is_not_poor():
    """Finding Q2 (2026-08-17): a QC output without Q20/Q30 is not measured,
    never 0.0% Poor; the accent is neutral."""
    fastp = QcInputs(fastp_payloads=(fastp_payload(),), seqkit=None,
                     classified=None, unclassified=None)
    seqkit = Case("s", seqkit=seqkit_rows((100, 150_000, 2100, None, None, 50.0),
                                          quality=False)).inputs()
    for inputs in (fastp, seqkit):
        view = base_quality_view(inputs, amplicon=False)
        for b in (view.q20, view.q30):
            assert b.value is None
            assert b.level == LEVEL_NOT_MEASURED and b.level != LEVEL_POOR
            assert b.label == "Not recorded"
            assert b.text == NO_VALUE_TEXT
        assert view.accent == LEVEL_NOT_MEASURED
    assert q20_band(None, True).level == LEVEL_NOT_MEASURED
    assert q20_band(0.0, False).level == LEVEL_POOR


def test_read_set_note_needs_both_counts():
    """The mismatch line needs SeqKit's count and a Kraken2 total of both
    classified and unclassified; an absent count is not a mismatch."""
    rows = seqkit_rows((100, 150_000, 2500, 80.0, 60.0, 49.0))

    def note(classified, unclassified):
        inputs = Case("n", seqkit=rows, classified=classified,
                      unclassified=unclassified).inputs()
        return (base_quality_view(inputs, amplicon=False).read_set,
                read_statistics_view(inputs, amplicon=False).read_set)

    caption = "Based on 100 reads measured by SeqKit"
    for classified, unclassified in ((None, None), (150, None), (None, 150)):
        for n in note(classified, unclassified):
            assert n.caption == caption and n.mismatch is None
    for n in note(150, 50):
        assert n.caption == caption
        assert n.mismatch.startswith("Kraken2 processed 200 reads")
    for n in note(60, 40):
        assert n.mismatch is None
    fastp = QcInputs(fastp_payloads=(fastp_payload(q20=0.9, q30=0.8),),
                     seqkit=None, classified=10, unclassified=10)
    assert base_quality_view(fastp, amplicon=False).read_set is None
    assert read_statistics_view(fastp, amplicon=False).read_set is None


def _rates_inputs(q20, q30):
    rows = seqkit_rows((100, 150_000, 2500, q20, q30, 49.0),
                       quality=q20 is not None or q30 is not None)
    return Case("a", seqkit=rows).inputs()


def test_the_accent_follows_the_cards_own_bands():
    """C7: the accent is the worse of the Q20 and Q30 levels, each judged
    against its own mode's band; not measured only when neither is. Dash
    judged the lower rate against fixed 30/45 bands, so an amplicon card
    with Q20 45 and Q30 20 had a Fair Q30 and a poor accent."""
    view = base_quality_view(_rates_inputs(45.0, 20.0), amplicon=True)
    assert (view.q20.level, view.q30.level) == (LEVEL_GOOD, LEVEL_FAIR)
    assert view.accent == LEVEL_FAIR
    order = [LEVEL_POOR, LEVEL_FAIR, LEVEL_GOOD]
    values = {False: (40.0, 55.0, 70.0, 20.0, 30.0, 50.0),
              True: (15.0, 30.0, 45.0, 5.0, 15.0, 30.0)}
    for amplicon, (q20p, q20f, q20g, q30p, q30f, q30g) in values.items():
        for q20 in (q20p, q20f, q20g):
            for q30 in (q30p, q30f, q30g):
                v = base_quality_view(_rates_inputs(q20, q30), amplicon=amplicon)
                worse = min(v.q20.level, v.q30.level, key=order.index)
                assert v.accent == worse, (amplicon, q20, q30)
    assert {base_quality_view(_rates_inputs(q20, q30), amplicon=a).accent
            for a in (False, True) for q20 in (40.0, 55.0, 70.0)
            for q30 in (5.0, 15.0, 30.0)} == set(order)
    none = base_quality_view(_rates_inputs(None, None), amplicon=True)
    assert none.accent == LEVEL_NOT_MEASURED


def test_a_card_states_one_source():
    """C13: when fastp kept nothing and SeqKit is read instead, the card does
    not draw fastp's curve or compare SeqKit's mean with fastp's raw mean
    (Dash keeps both from fastp)."""
    case = Case("m", fastp=(fastp_payload(reads=0, bases=0, before_reads=100,
                                          before_bases=500_000,
                                          curve=curve(50)),),
                seqkit=seqkit_rows((100, 150_000, 2500, 80.0, 60.0, 49.0)))
    base = base_quality_view(case.inputs(), amplicon=False)
    read = read_statistics_view(case.inputs(), amplicon=False)
    assert base.source == read.source == "seqkit"
    assert base.curve == ()
    assert base.curve_note == ("Per-position quality curve not available "
                               "(Chopper QC)")
    assert read.length_change_pct is None and read.length_change_text is None


def test_gc_words_follow_their_levels():
    for value, level, label in ((50.0, LEVEL_GOOD, "Normal"),
                                (40.0, LEVEL_GOOD, "Normal"),
                                (60.0, LEVEL_GOOD, "Normal"),
                                (39.9, LEVEL_FAIR, "Unusual"),
                                (65.0, LEVEL_FAIR, "Unusual"),
                                (34.9, LEVEL_POOR, "Atypical"),
                                (65.1, LEVEL_POOR, "Atypical")):
        b = gc_band(value)
        assert (b.level, b.label, b.text) == (level, label, f"{value:.1f}%")
    assert gc_band(None).level == LEVEL_NOT_MEASURED
    assert gc_band(None).text == NO_VALUE_TEXT


def test_decimals_travel_as_number_and_text():
    view = base_quality_view(CASES[0].inputs(), amplicon=False)
    assert view.q20.value == pytest.approx(82.0, abs=0.01)
    assert view.q20.text == "82.0%"
    read = read_statistics_view(CASES[0].inputs(), amplicon=False)
    assert read.mean_length == pytest.approx(1300.0)
    assert read.mean_length_text == "1,300 bp"
    assert read.length_change_pct == pytest.approx((1300 - 1200) / 1200 * 100)
    assert read.length_change_text == "8.3% vs raw"


def test_curve_is_at_most_150_values():
    assert len(base_quality_view(CASES[0].inputs(), amplicon=False).curve) == 150
    assert base_quality_view(CASES[1].inputs(), amplicon=False).curve == ()


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_views_are_json_safe(case):
    for build in (base_quality_view, read_statistics_view):
        view = build(case.inputs(), amplicon=case.amplicon)
        if view is None:
            continue
        data = json.loads(json.dumps(dataclasses.asdict(view), allow_nan=False))
        assert all(math.isfinite(v) for v in data.get("curve", ()))


def test_qc_cards_import_no_pydantic():
    import nanometa_live.viewmodels.qc_cards as mod
    source = open(mod.__file__).read()
    assert "pydantic" not in source and "fastapi" not in source
