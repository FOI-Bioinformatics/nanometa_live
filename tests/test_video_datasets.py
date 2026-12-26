"""Staged datasets for the scripted videos, read through the real loaders.

A recipe is only useful if the application reads it the way the storyboard
says it will, so every assertion here goes through the loaders the
dashboard itself calls.
"""
import filecmp
import time
from pathlib import Path

import pytest
import yaml

from nanometa_live.app.utils.callback_helpers import get_classification_stats
from nanometa_live.core.parsers.blast_validation_parser import get_validation_parser
from nanometa_live.core.utils.attribution import is_negative_control
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
from scripts.video import RECIPE_NAMES
from scripts.video.datasets import RECIPES, build

REPO_ROOT = Path(__file__).resolve().parent.parent
F_TULARENSIS = 263
B_ANTHRACIS = 1392


@pytest.fixture(autouse=True)
def _fresh_caches():
    clear_all_loader_caches()
    yield
    clear_all_loader_caches()


def _frame(root: Path, sample: str = "All Samples"):
    clear_all_loader_caches()
    return load_kraken_data(str(root), sample)


def _cumul(df, taxid: int) -> int:
    rows = df[df["taxid"] == taxid]
    return int(rows["cumul_reads"].iloc[0]) if len(rows) else 0


def _total(df) -> int:
    classified, unclassified, _ = get_classification_stats(df)
    return int(classified + unclassified)


def test_recipe_names_match_the_registry():
    assert set(RECIPES) == set(RECIPE_NAMES)


def test_detection_run_grows(tmp_path):
    data = build("detection_run", tmp_path)
    assert data.steps == 4 and data.step == 0
    first = _frame(data.root)
    assert _cumul(first, F_TULARENSIS) == 0
    data.advance(3)
    last = _frame(data.root)
    assert _cumul(last, F_TULARENSIS) == 1840 + 310
    assert _total(last) > _total(first)


def test_detection_run_names_two_barcodes_at_the_end(tmp_path):
    data = build("detection_run", tmp_path)
    data.advance(3)
    assert _cumul(_frame(data.root, "barcode03"), F_TULARENSIS) == 1840
    assert _cumul(_frame(data.root, "barcode05"), F_TULARENSIS) == 310
    assert _cumul(_frame(data.root, "barcode01"), F_TULARENSIS) == 0


def test_detection_run_final_step_has_confirmation(tmp_path):
    data = build("detection_run", tmp_path)
    assert not (data.root / "validation").exists()
    data.advance(3)
    results = get_validation_parser(str(data.root)).get_validation_results()
    methods = {
        ("minimap2" if "minimap2" in str(r.validation_method) else "blast")
        for r in results
        if r.sample_id == "barcode03" and int(r.taxid) == F_TULARENSIS
    }
    assert methods == {"blast", "minimap2"}


def test_all_clear_has_no_watched_organism(tmp_path):
    data = build("all_clear", tmp_path)
    watchlist = yaml.safe_load(
        (REPO_ROOT / "nanometa_live/core/config/data/watchlists/"
         "cdc_bioterrorism.yaml").read_text()
    )
    watched = {p["taxid_ncbi"] for p in watchlist["pathogens"] if p.get("taxid_ncbi")}
    df = _frame(data.root)
    assert _total(df) > 200_000
    assert not watched & set(df["taxid"].tolist())


def test_too_shallow_has_six_reads_in_total(tmp_path):
    data = build("too_shallow", tmp_path)
    assert _total(_frame(data.root)) == 6


def test_negative_control_sample_is_recognised(tmp_path):
    data = build("negative_control", tmp_path)
    assert is_negative_control("NTC", {})
    assert _cumul(_frame(data.root, "NTC"), B_ANTHRACIS) == 6
    assert _cumul(_frame(data.root, "barcode02"), B_ANTHRACIS) == 2100


def test_confirmation_has_blast_and_coverage(tmp_path):
    data = build("confirmation", tmp_path)
    results = get_validation_parser(str(data.root)).get_validation_results()
    assert {r.sample_id for r in results} >= {"barcode01", "barcode05"}


@pytest.mark.parametrize("name", RECIPE_NAMES)
def test_files_are_backdated(tmp_path, name):
    data = build(name, tmp_path)
    data.advance(data.steps - 1)
    newest = max(p.stat().st_mtime for p in data.root.rglob("*") if p.is_file())
    assert time.time() - newest >= 2


def test_build_is_deterministic(tmp_path):
    a = build("detection_run", tmp_path / "a")
    b = build("detection_run", tmp_path / "b")
    a.advance(3)
    b.advance(3)
    files_a = sorted(p.relative_to(a.root) for p in a.root.rglob("*") if p.is_file())
    files_b = sorted(p.relative_to(b.root) for p in b.root.rglob("*") if p.is_file())
    assert files_a == files_b and files_a
    _, mismatch, errors = filecmp.cmpfiles(a.root, b.root, files_a, shallow=False)
    assert not mismatch and not errors


def test_build_wipes_a_previous_tree(tmp_path):
    data = build("detection_run", tmp_path)
    data.advance(3)
    again = build("detection_run", tmp_path)
    assert again.step == 0
    assert not (again.root / "validation").exists()


def test_advance_refuses_a_step_that_does_not_exist(tmp_path):
    data = build("all_clear", tmp_path)
    with pytest.raises(ValueError, match="all_clear"):
        data.advance(5)


def test_detection_run_confirmation_reads_as_confirmed(tmp_path):
    """The staged confirmation must carry its read totals.

    Without them the Validation tab shows "1,780 of 0" and grades a 98%
    match as Low Confidence, which is not what the storyboard narrates.
    """
    data = build("detection_run", tmp_path)
    data.advance(3)
    results = [
        r for r in get_validation_parser(str(data.root)).get_validation_results()
        if int(r.taxid) == F_TULARENSIS
    ]
    assert {r.sample_id for r in results} == {"barcode03", "barcode05"}
    assert all(r.total_reads > 0 for r in results)
    assert {str(r.status).lower().rsplit(".", 1)[-1] for r in results} == {"confirmed"}


def test_before_first_run_has_reads_and_a_database_but_no_results(tmp_path):
    """The state the Configuration video starts from: nothing analysed yet."""
    import gzip

    from nanometa_live.core.utils.kraken_utils import check_kraken_db

    data = build("before_first_run", tmp_path)
    reads = sorted((data.root / "sequencing_run").glob("barcode*/*.fastq.gz"))
    assert len({p.parent.name for p in reads}) == 4
    with gzip.open(reads[0], "rt") as handle:
        first = handle.readline()
    assert first.startswith("@")
    ok, missing = check_kraken_db(str(data.root / "kraken2_db"))
    assert ok, missing
    assert not (data.root / "kraken2").exists()
    assert RECIPES["before_first_run"].viewer is False
    assert RECIPES["all_clear"].viewer is True


def test_before_first_run_carries_a_config_for_the_command_line(tmp_path):
    data = build("before_first_run", tmp_path)
    config = yaml.safe_load((data.root / "config.yaml").read_text())
    assert config["kraken_db"] == str(data.root / "kraken2_db")
    assert config["nanopore_output_directory"] == str(data.root / "sequencing_run")


def test_backdating_never_reaches_through_a_link(tmp_path):
    """The before-first-run folder links to the pipeline checkout. Stamping
    old times on a staged tree must not touch the checkout behind the link.
    """
    import os

    from scripts.video.datasets import backdate

    outside = tmp_path / "checkout"
    outside.mkdir()
    (outside / "main.nf").write_text("workflow {}\n")
    before = (outside / "main.nf").stat().st_mtime_ns
    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "report.txt").write_text("x")
    (staged / "nanometanf").symlink_to(outside, target_is_directory=True)
    (staged / "linked_file").symlink_to(outside / "main.nf")

    backdate(staged, age_seconds=3600)

    assert (outside / "main.nf").stat().st_mtime_ns == before
    assert time.time() - (staged / "report.txt").stat().st_mtime > 3000
