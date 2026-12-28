"""Per-sample organism rows are cached on the identity of the loader's frame.

``_load_per_sample_organisms`` derived every sample's species rows again on
every build, and the per-tick memo above it rebuilds on every epoch, so one
barcode's new report re-derived all of them: at 96 samples with 129 watched
organisms that was about 92% of the difference between the verdict with and
without a watchlist (profile of 2026-11-27). The rows of one sample are now
reused while ``load_kraken_data`` answers with the frame object its own
mtime cache stored for that sample; a transient answer (a stand-in, a report
inside its stability window) is never stored there, so it is derived again
every time.

The equivalence checks compare with ``_oracle``, the body of the function as
it was before the cache (copied here), so the test does not compare the new
code with itself.
"""

import os
import shutil
import time
from pathlib import Path

import pytest

from nanometa_live.app.tabs import dashboard_helpers as dh
from nanometa_live.app.utils import organisms_memo
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from scripts.perf import fixtures as fx

pytestmark = pytest.mark.unit

N = 12
_REAL_TO_ORGANISMS = dh._species_df_to_organisms
_REAL_DISCOVERY = dh._species_discovery_df


# ---------------------------------------------------------------------------
# The oracle: _load_per_sample_organisms and _sample_organisms_above_floor as
# they were at f0e1d36, with the measurement gap unmeasured_samples reports.
# ---------------------------------------------------------------------------
def _oracle_sample(main_dir, sample):
    try:
        kraken_df = load_kraken_data(main_dir, sample)
        if kraken_df.empty:
            return None
        species_df = _REAL_DISCOVERY(kraken_df)
        if species_df.empty:
            return []
        return _REAL_TO_ORGANISMS(species_df)
    except Exception:
        return None


def _oracle(main_dir, available_samples, config=None):
    real_samples = [s for s in available_samples if s != "All Samples"]
    if not real_samples:
        return {}, []
    taxid_to_samples = {}
    unreadable = []
    for sample in real_samples:
        organisms = _oracle_sample(main_dir, sample)
        if organisms is None:
            unreadable.append(sample)
            continue
        is_nc = dh.is_negative_control(sample, config)
        for org in organisms:
            taxid_to_samples.setdefault(org["taxid"], []).append({
                "sample": sample,
                "reads": org["reads"],
                "abundance": org["abundance"],
                "is_negative_control": is_nc,
            })
    for taxid in taxid_to_samples:
        taxid_to_samples[taxid].sort(key=lambda x: x["reads"], reverse=True)
    n_readable = len(real_samples) - len(unreadable)
    return taxid_to_samples, (list(unreadable) if n_readable else [])


def _typed(taxid_to_samples):
    """Key order, row order, field order, and each value with its type."""
    return [
        (taxid, type(taxid).__name__,
         [[(k, type(v).__name__, v) for k, v in row.items()] for row in rows])
        for taxid, rows in taxid_to_samples.items()
    ]


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------
class Builds:
    """Counts the derivations of one build and checks it against the oracle."""

    def __init__(self, monkeypatch):
        self.calls = 0

        def counting(species_df):
            self.calls += 1
            return _REAL_TO_ORGANISMS(species_df)

        monkeypatch.setattr(dh, "_species_df_to_organisms", counting)
        monkeypatch.setattr(loader_utils, "_freshness_epoch", 1)

    @staticmethod
    def new_epoch():
        # What check_data_freshness does once per poll when the tree moved.
        loader_utils._freshness_epoch += 1

    def build(self, main_dir, samples, config=None):
        """Derivation count of one build; asserts equality with the oracle."""
        self.new_epoch()
        self.calls = 0
        got = dh._load_per_sample_organisms(str(main_dir), samples, config)
        gap = dh.unmeasured_samples(str(main_dir), samples, config)
        derived = self.calls
        want, want_gap = _oracle(str(main_dir), samples, config)
        assert _typed(got) == _typed(want)
        assert gap == want_gap
        return derived


@pytest.fixture(autouse=True)
def _cold():
    clear_all_loader_caches()
    getattr(organisms_memo, "_sample_lists", {}).clear()
    yield
    clear_all_loader_caches()
    getattr(organisms_memo, "_sample_lists", {}).clear()


def _tree(tmp_path, layout, seed=1337, n=N):
    spec = fx.FixtureSpec(n_samples=n, layout=layout, taxa_per_report=300,
                          batches_per_sample=3, seed=seed)
    root = fx.build_fixture(spec, tmp_path / f"fx-{seed}")
    return root, ["All Samples"] + spec.sample_names


def _reports(root, sample, layout):
    kraken = Path(root) / "kraken2"
    if layout == "batch":
        return [kraken / f"{sample}.kraken2.report.txt"]
    return sorted((kraken / sample / "batch_reports").glob("batch_*.kraken2.report.txt"))


_seq = [0]


def _settled_stamp(path):
    """An mtime past the stability window, newer than the rest of the tree."""
    _seq[0] += 1
    stamp = time.time() - 3.0 + _seq[0] * 0.01
    os.utime(path, (stamp, stamp))


def _shift_counts(path, extra=1000):
    """Raise the first species row's counts, so the sample's values change."""
    out, done = [], False
    for line in Path(path).read_text().splitlines(keepends=True):
        parts = line.rstrip("\n").split("\t")
        if not done and len(parts) >= 6 and parts[3].strip() == "S":
            parts[1] = str(int(parts[1]) + extra)
            parts[2] = str(int(parts[2]) + extra)
            line = "\t".join(parts) + "\n"
            done = True
        out.append(line)
    Path(path).write_text("".join(out))
    _settled_stamp(path)


def _add_sample(root, layout, source, name):
    kraken = Path(root) / "kraken2"
    if layout == "batch":
        target = kraken / f"{name}.kraken2.report.txt"
        shutil.copyfile(kraken / f"{source}.kraken2.report.txt", target)
    else:
        shutil.copytree(kraken / source, kraken / name)
    for report in _reports(root, name, layout):
        _shift_counts(report, extra=77)


def _remove_sample(root, layout, name):
    kraken = Path(root) / "kraken2"
    if layout == "batch":
        (kraken / f"{name}.kraken2.report.txt").unlink()
    else:
        shutil.rmtree(kraken / name)


# ---------------------------------------------------------------------------
# 1 and 2: equivalence with the oracle, and the cost of each step
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("layout", ["batch", "realtime_incremental"])
def test_rows_equal_the_oracle_and_only_changed_samples_are_derived(
        tmp_path, monkeypatch, layout):
    builds = Builds(monkeypatch)
    root, samples = _tree(tmp_path, layout)
    # Built now: building a tree resets every loader cache (fixture check).
    other, other_samples = _tree(tmp_path, layout, seed=4242)

    assert builds.build(root, samples) == N, "cold build"
    assert builds.build(root, samples) == 0, "nothing changed, new epoch"

    _shift_counts(_reports(root, "barcode02", layout)[-1])
    assert builds.build(root, samples) == 1, "one sample changed"
    assert builds.build(root, samples) == 0, "after the change"

    _add_sample(root, layout, "barcode01", "barcode13")
    grown = samples + ["barcode13"]
    assert builds.build(root, grown) == 1, "sample added"
    assert builds.build(root, grown) == 0

    _remove_sample(root, layout, "barcode13")
    assert builds.build(root, samples) == 0, "sample removed"
    assert not [k for k in organisms_memo._sample_lists if k[1] == "barcode13"]

    # Unmeasured: the sample is listed and has no report.
    saved = {p: p.read_bytes() for p in _reports(root, "barcode03", layout)}
    _remove_sample(root, layout, "barcode03")
    assert builds.build(root, samples) == 0, "no report: nothing to derive"
    assert dh.unmeasured_samples(str(root), samples) == ["barcode03"]
    for path, data in saved.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        _settled_stamp(path)
    assert builds.build(root, samples) == 1, "report restored"
    assert dh.unmeasured_samples(str(root), samples) == []

    # Unreadable: a settled report that does not parse; the loader serves
    # the last-good frame as a stand-in, which is transient.
    target = _reports(root, "barcode04", layout)[-1]
    good = target.read_bytes()
    target.write_text("not a kraken2 report\n" * 4)
    _settled_stamp(target)
    assert builds.build(root, samples) == 1, "unreadable: stand-in derived"
    assert builds.build(root, samples) == 1, "stand-in derived again"
    target.write_bytes(good)
    _settled_stamp(target)
    assert builds.build(root, samples) == 1, "recovered"
    assert builds.build(root, samples) == 0

    # The negative-control flag comes from the configuration of the build.
    declared = {"negative_control_samples": ["barcode05"]}
    assert builds.build(root, samples, declared) == 0, "control declared"
    assert builds.build(root, samples, {}) == 0, "control undeclared"
    assert builds.build(root, samples, declared) == 0

    # A second results directory, alternately with the first.
    assert builds.build(other, other_samples) == N, "second directory, cold"
    assert builds.build(root, samples) == 0
    assert builds.build(other, other_samples) == 0
    assert builds.build(root, samples, declared) == 0


def test_a_transient_frame_is_derived_on_every_build(tmp_path, monkeypatch):
    builds = Builds(monkeypatch)
    root, samples = _tree(tmp_path, "batch", n=2)
    assert builds.build(root, samples) == 2
    before = dh._load_per_sample_organisms(str(root), samples)

    # Rewritten in place; the loaders' clock says 0.3 s later, inside the
    # stability window, so the loader serves the last-good frame.
    target = _reports(root, "barcode01", "batch")[0]
    _shift_counts(target)
    written = time.time()
    os.utime(target, (written, written))
    clock = {"now": written + 0.3}
    monkeypatch.setattr(loader_utils.time, "time", lambda: clock["now"])

    assert builds.build(root, samples) == 1, "stand-in derived"
    assert builds.build(root, samples) == 1, "stand-in derived again"
    during = dh._load_per_sample_organisms(str(root), samples)
    assert _typed(during) == _typed(before), "the stand-in holds the old counts"

    clock["now"] = written + 5.0   # the window has passed; no mtime moved
    assert builds.build(root, samples) == 1, "settled report derived"
    after = dh._load_per_sample_organisms(str(root), samples)
    assert _typed(after) != _typed(before)
    assert builds.build(root, samples) == 0, "settled report reused"


def test_a_frame_the_loader_did_not_cache_is_never_reused(tmp_path, monkeypatch):
    """A frame handed back by a stub (or a canonical JSON answer) is not the
    loader's cached object, so the rows are derived each time even though the
    caller passes the same object twice."""
    builds = Builds(monkeypatch)
    root, samples = _tree(tmp_path, "batch", n=2)
    builds.build(root, samples)
    assert builds.build(root, samples) == 0, "the loader's own frames are reused"
    frame = load_kraken_data(str(root), "barcode01").copy()
    monkeypatch.setattr(dh, "load_kraken_data", lambda *a, **k: frame)
    builds.calls = 0
    dh._load_per_sample_organisms(str(root), samples)
    dh._load_per_sample_organisms(str(root), samples)
    assert builds.calls == 4


# ---------------------------------------------------------------------------
# 3: isolation
# ---------------------------------------------------------------------------
def test_both_reset_paths_clear_the_cache(tmp_path, monkeypatch):
    from scripts.perf import instrument

    builds = Builds(monkeypatch)
    root, samples = _tree(tmp_path, "batch", n=3)
    builds.build(root, samples)
    assert getattr(organisms_memo, "_sample_lists", {}), "populated"
    clear_all_loader_caches()
    assert not organisms_memo._sample_lists

    builds.build(root, samples)
    assert organisms_memo._sample_lists
    instrument.reset_caches()
    assert not organisms_memo._sample_lists


def test_a_consumer_mutating_rows_cannot_change_the_next_build(
        tmp_path, monkeypatch):
    builds = Builds(monkeypatch)
    root, samples = _tree(tmp_path, "batch", n=3)
    builds.build(root, samples)
    first = dh._load_per_sample_organisms(str(root), samples)
    for rows in first.values():
        rows[0]["reads"] = -1
        rows[0]["sample"] = "tampered"
        rows.append({"sample": "extra", "reads": 0})
    first.clear()
    assert builds.build(root, samples) == 0, "served from the cache"

    rows = dh._sample_organisms_above_floor(str(root), "barcode01")
    with pytest.raises(TypeError):
        rows[0]["reads"] = -1
    assert builds.build(root, samples) == 0


def test_entries_do_not_outlive_their_frames(tmp_path, monkeypatch):
    builds = Builds(monkeypatch)
    first, first_samples = _tree(tmp_path, "batch", n=3)
    second, second_samples = _tree(tmp_path, "batch", seed=99, n=3)
    builds.build(first, first_samples)
    entries = getattr(organisms_memo, "_sample_lists", {})
    assert {k[0] for k in entries} == {str(first)}

    # The loader forgets the first directory's frames (a cache eviction);
    # the next build of any directory drops the entries derived from them.
    loader_utils.clear_data_cache()
    builds.build(second, second_samples)
    assert {k[0] for k in organisms_memo._sample_lists} == {str(second)}
