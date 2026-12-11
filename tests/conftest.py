"""
Pytest configuration and shared fixtures for Nanometa Live tests.

This module provides:
- Test dataset fixtures with variable species counts (1-100)
- Mock data loaders
- Dash app testing utilities
- Data validation helpers
"""

import pytest
import pandas as pd
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Home-directory sandbox (set at IMPORT time, before any test module import
# can construct a singleton that reads the env lazily).
#
# Anything that resolves a data or project directory without an explicit
# path falls back to NANOMETA_DATA_DIR / NANOMETA_PROJECT_DIR, and with
# neither set, to the operator's real ~/.nanometa and ~/nanometa-projects.
# A test that forgets to isolate itself then WRITES THERE: a 2026-08-25 full
# suite run rewrote a 57-byte mock 263.fasta into the real
# ~/.nanometa/genomes/, which shadowed the real genome and made every
# GUI-launched minimap2 validation map against 20 bp of ACGT ("rejected"
# across the board, an empty Validation tab on real runs).
#
# Tests that exercise the env resolution itself keep working: they set or
# delete these variables with monkeypatch, which restores the sandbox value
# afterwards. Pinned by tests/test_home_isolation.py.
# ---------------------------------------------------------------------------
import atexit
import shutil
import tempfile

_HOME_SANDBOX = tempfile.mkdtemp(prefix="nanometa-test-home-")
os.environ["NANOMETA_DATA_DIR"] = os.path.join(_HOME_SANDBOX, "data")
os.environ["NANOMETA_PROJECT_DIR"] = os.path.join(_HOME_SANDBOX, "project")
atexit.register(shutil.rmtree, _HOME_SANDBOX, True)


def pytest_configure(config):
    """Register custom markers used in this suite.

    The ``slow`` marker is used to gate end-to-end smoke tests that
    invoke external binaries (Nextflow, conda, datasets) and take many
    minutes. Run them explicitly with ``pytest -m slow``.
    """
    config.addinivalue_line(
        "markers",
        "slow: end-to-end test requiring external binaries; not run by default.",
    )


def _e2e_decision():
    """(action, reason) from tests/e2e_gate.py for this environment."""
    from tests.e2e_gate import e2e_gate
    importable = False
    built = False
    if os.environ.get("NANOMETA_E2E") == "1":
        try:
            import playwright.sync_api  # noqa: F401
            importable = True
        except ImportError:
            pass
        from nanometa_live.web import frontend_built
        built = frontend_built()
    return e2e_gate(os.environ.get("NANOMETA_E2E"),
                    playwright_importable=importable, built=built)


def pytest_collection_modifyitems(config, items):
    """Decide the fate of tests marked ``e2e`` (see tests/e2e_gate.py).

    Without NANOMETA_E2E=1 they skip; with it, a missing playwright or build
    fails the session instead of skipping every test. Nothing is imported
    when no collected test carries the marker.
    """
    e2e = [item for item in items if item.get_closest_marker("e2e")]
    if not e2e:
        return
    action, reason = _e2e_decision()
    if action == "run":
        return
    if action == "fail":
        raise pytest.UsageError(reason)
    skip = pytest.mark.skip(reason=reason)
    for item in e2e:
        item.add_marker(skip)


def _backdate_mtime(path, seconds=5):
    """Set a file's mtime to *seconds* ago so it passes the stability check."""
    old_time = time.time() - seconds
    os.utime(str(path), (old_time, old_time))


def _backdate_all_files(directory: Path, seconds: int = 5) -> None:
    """Recursively backdate all files in a directory tree."""
    for root, _dirs, files in os.walk(str(directory)):
        for fname in files:
            _backdate_mtime(os.path.join(root, fname), seconds)


def _backdate_fresh_files(directory: Path, seconds: int = 5) -> None:
    """Backdate only the files younger than *seconds*.

    For the dataset tree that every xdist worker shares. Each worker enters
    the session fixture on its own; backdating every file to that worker's
    ``now - seconds`` moved the newest mtime, and so the results
    fingerprint, under tests running in the other workers (a hub test saw
    ``results.changed`` between two ticks). A file already older than
    *seconds* is left alone, so only a freshly generated tree is touched,
    once.
    """
    cutoff = time.time() - seconds
    for root, _dirs, files in os.walk(str(directory)):
        for fname in files:
            path = os.path.join(root, fname)
            try:
                if os.stat(path).st_mtime > cutoff:
                    os.utime(path, (cutoff, cutoff))
            except FileNotFoundError:
                pass


# Test dataset paths
TEST_DATA_DIR = Path("/tmp/nanometa_test_datasets")

DATASETS = {
    "single_species": TEST_DATA_DIR / "01_single_species",
    "low_diversity": TEST_DATA_DIR / "02_low_diversity",
    "medium_diversity": TEST_DATA_DIR / "03_medium_diversity",
    "high_diversity": TEST_DATA_DIR / "04_high_diversity",
    "very_high_diversity": TEST_DATA_DIR / "05_very_high_diversity",
    "pathogen_detected": TEST_DATA_DIR / "06_pathogen_detected",
    "low_quality": TEST_DATA_DIR / "07_low_quality",
    "mixed_quality": TEST_DATA_DIR / "08_mixed_quality"
}


@pytest.fixture(scope="session")
def test_datasets() -> Dict[str, Path]:
    """Provide paths to all test datasets, generating if missing.

    Under ``pytest-xdist``, every worker spawns its own pytest session and
    therefore enters this session-scoped fixture independently. Without a
    cross-process lock the workers race on ``TEST_DATA_DIR`` and corrupt
    the shared dataset. ``filelock.FileLock`` serialises the generation
    step; subsequent workers find the datasets already on disk and skip
    the generator.
    """
    import filelock

    TEST_DATA_DIR.mkdir(parents=True, exist_ok=True)
    lockfile = TEST_DATA_DIR.parent / ".nanometa_test_datasets.lock"

    with filelock.FileLock(str(lockfile)):
        missing = [name for name, path in DATASETS.items() if not path.exists()]
        if missing:
            # Auto-generate datasets instead of skipping
            import sys
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
            from generate_test_datasets import main as generate_main
            generate_main()

            # Verify generation succeeded
            still_missing = [name for name, path in DATASETS.items() if not path.exists()]
            if still_missing:
                pytest.skip(f"Failed to generate test datasets: {still_missing}")

        # Backdate freshly generated files so they pass the file stability
        # check, without moving the mtimes other workers' tests are reading.
        _backdate_fresh_files(TEST_DATA_DIR)

    return DATASETS


@pytest.fixture(params=[
    "single_species",
    "low_diversity",
    "medium_diversity",
    "high_diversity"
])
def dataset_path(request, test_datasets) -> Path:
    """Parametrized fixture providing each dataset path."""
    return test_datasets[request.param]


@pytest.fixture
def kraken_data_single(test_datasets) -> pd.DataFrame:
    """Load single species Kraken2 data."""
    from nanometa_live.core.utils.classification_loaders import load_kraken_data
    return load_kraken_data(str(test_datasets["single_species"]))


@pytest.fixture
def kraken_data_medium(test_datasets) -> pd.DataFrame:
    """Load medium diversity Kraken2 data."""
    from nanometa_live.core.utils.classification_loaders import load_kraken_data
    return load_kraken_data(str(test_datasets["medium_diversity"]))


@pytest.fixture
def kraken_data_high(test_datasets) -> pd.DataFrame:
    """Load high diversity Kraken2 data."""
    from nanometa_live.core.utils.classification_loaders import load_kraken_data
    return load_kraken_data(str(test_datasets["high_diversity"]))


@pytest.fixture
def kraken_data_all(test_datasets) -> Dict[str, pd.DataFrame]:
    """Load all test datasets."""
    from nanometa_live.core.utils.classification_loaders import load_kraken_data

    data = {}
    for name, path in test_datasets.items():
        data[name] = load_kraken_data(str(path))

    return data


@pytest.fixture
def sample_config() -> Dict[str, Any]:
    """Provide sample app configuration."""
    return {
        "main_dir": str(TEST_DATA_DIR / "01_single_species"),
        "visualization_only": True,
        "species_of_interest": [],
        "update_interval": 5000
    }


@pytest.fixture
def sample_status() -> Dict[str, Any]:
    """Provide sample backend status."""
    return {
        "running": False,
        "visualization_mode": True
    }


@pytest.fixture(scope="session")
def realtime_output_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Provide a simulated real-time pipeline output directory."""
    base = tmp_path_factory.mktemp("realtime_output")

    kraken_dir = base / "kraken2"
    kraken_dir.mkdir()
    fastp_dir = base / "fastp"
    fastp_dir.mkdir()

    cumulative_report = (
        " 0.00\t0\t0\tU\t0\tunclassified\n"
        "100.00\t150\t0\tR\t1\troot\n"
        "100.00\t150\t0\tD\t2\t  Bacteria\n"
        "100.00\t150\t150\tS\t562\t    Escherichia coli\n"
    )
    (kraken_dir / "barcode01.cumulative.kraken2.report.txt").write_text(cumulative_report)

    batch_report = (
        " 0.00\t0\t0\tU\t0\tunclassified\n"
        "100.00\t50\t0\tR\t1\troot\n"
        "100.00\t50\t0\tD\t2\t  Bacteria\n"
        "100.00\t50\t50\tS\t562\t    Escherichia coli\n"
    )
    (kraken_dir / "barcode01_batch0.kraken2.report.txt").write_text(batch_report)

    standard_report = (
        " 0.00\t0\t0\tU\t0\tunclassified\n"
        "100.00\t100\t0\tR\t1\troot\n"
        "100.00\t100\t0\tD\t2\t  Bacteria\n"
        "100.00\t100\t100\tS\t562\t    Escherichia coli\n"
    )
    (kraken_dir / "barcode01.kraken2.report.txt").write_text(standard_report)

    fastp_json = (
        '{"summary":{"before_filtering":{"total_reads":1000,"total_bases":500000},'
        '"after_filtering":{"total_reads":950,"total_bases":475000,"q30_rate":0.92}},'
        '"filtering_result":{"passed_filter_reads":950,"low_quality_reads":30,'
        '"too_short_reads":15,"too_many_N_reads":5}}'
    )
    (fastp_dir / "barcode01.fastp.json").write_text(fastp_json)

    _backdate_all_files(base)
    return base


@pytest.fixture(scope="session")
def batch_output_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Provide a simulated batch pipeline output directory."""
    base = tmp_path_factory.mktemp("batch_output")

    kraken_dir = base / "kraken2"
    kraken_dir.mkdir()
    fastp_dir = base / "fastp"
    fastp_dir.mkdir()

    standard_report = (
        " 0.00\t0\t0\tU\t0\tunclassified\n"
        "100.00\t200\t0\tR\t1\troot\n"
        "100.00\t200\t0\tD\t2\t  Bacteria\n"
        "100.00\t200\t200\tS\t562\t    Escherichia coli\n"
    )
    (kraken_dir / "barcode01.kraken2.report.txt").write_text(standard_report)

    fastp_json = (
        '{"summary":{"before_filtering":{"total_reads":1000,"total_bases":500000},'
        '"after_filtering":{"total_reads":950,"total_bases":475000,"q30_rate":0.92}},'
        '"filtering_result":{"passed_filter_reads":950,"low_quality_reads":30,'
        '"too_short_reads":15,"too_many_N_reads":5}}'
    )
    (fastp_dir / "barcode01.fastp.json").write_text(fastp_json)

    _backdate_all_files(base)
    return base


@pytest.fixture(scope="session")
def malformed_output_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Provide a directory with malformed output files for error handling tests."""
    base = tmp_path_factory.mktemp("malformed_output")

    kraken_dir = base / "kraken2"
    kraken_dir.mkdir()
    fastp_dir = base / "fastp"
    fastp_dir.mkdir()
    validation_dir = base / "validation" / "minimap2"
    validation_dir.mkdir(parents=True)

    (kraken_dir / "bad_columns.kraken2.report.txt").write_text(
        "col1\tcol2\tcol3\n"
        "a\tb\tc\n"
    )
    (kraken_dir / "truncated.kraken2.report.txt").write_text("X")
    (fastp_dir / "corrupt.fastp.json").write_text("not json {")
    (validation_dir / "empty.paf").write_text("")

    _backdate_all_files(base)
    return base


@pytest.fixture(scope="session")
def multi_analysis_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Provide a directory with multiple timestamped analysis runs."""
    base = tmp_path_factory.mktemp("multi_analysis")

    report_100 = (
        " 0.00\t0\t0\tU\t0\tunclassified\n"
        "100.00\t100\t0\tR\t1\troot\n"
        "100.00\t100\t0\tD\t2\t  Bacteria\n"
        "100.00\t100\t100\tS\t562\t    Escherichia coli\n"
    )
    report_200 = (
        " 0.00\t0\t0\tU\t0\tunclassified\n"
        "100.00\t200\t0\tR\t1\troot\n"
        "100.00\t200\t0\tD\t2\t  Bacteria\n"
        "100.00\t200\t200\tS\t562\t    Escherichia coli\n"
    )

    for dirname, content in [
        ("analysis_20240101_120000", report_100),
        ("analysis_20240102_120000", report_200),
    ]:
        kraken_dir = base / dirname / "kraken2"
        kraken_dir.mkdir(parents=True)
        (kraken_dir / "barcode01.kraken2.report.txt").write_text(content)

    _backdate_all_files(base)
    return base


# Validation helper functions

def validate_kraken_hierarchy(df: pd.DataFrame, require_root: bool = True) -> List[str]:
    """
    Validate Kraken2 report hierarchy integrity.

    Args:
        df: Kraken2 DataFrame to validate
        require_root: If True, require unclassified and root entries (full report).
                     If False, allow domain subtrees without root (filtered data).

    Returns:
        List of validation errors (empty if valid)
    """
    errors = []

    # Check required columns
    required_cols = ["%", "cumul_reads", "reads", "rank", "taxid", "name"]
    missing_cols = set(required_cols) - set(df.columns)
    if missing_cols:
        errors.append(f"Missing columns: {missing_cols}")
        return errors

    # Check for empty dataframe
    if df.empty:
        errors.append("DataFrame is empty")
        return errors

    # Check indentation consistency (2 spaces per level)
    # Note: After filtering, indentation may not start at 0, so check relative jumps
    prev_indent = None
    for idx, row in df.iterrows():
        name_full = row["name"]
        indent = len(name_full) - len(name_full.lstrip())

        if prev_indent is not None:
            # Indentation should increase by 2 or decrease to any previous level
            if indent > prev_indent and (indent - prev_indent) != 2:
                # Allow this for filtered data (domain subtrees may have irregular indentation)
                if require_root:
                    errors.append(f"Invalid indentation jump at {row['name'].strip()}: {prev_indent} -> {indent}")

        prev_indent = indent

    # Check unclassified entry exists (only for full reports)
    if require_root:
        unclassified = df[df["taxid"] == 0]
        if unclassified.empty:
            errors.append("Missing unclassified entry (taxid=0)")

        # Check root entry exists
        root = df[df["taxid"] == 1]
        if root.empty:
            errors.append("Missing root entry (taxid=1)")

    # Check taxonomy rank codes
    valid_ranks = ["U", "R", "D", "P", "C", "O", "F", "G", "S", "S1"]
    invalid_ranks = df[~df["rank"].isin(valid_ranks)]
    if not invalid_ranks.empty:
        errors.append(f"Invalid taxonomy ranks found: {invalid_ranks['rank'].unique()}")

    # Check read counts are non-negative
    negative_reads = df[df["reads"] < 0]
    if not negative_reads.empty:
        errors.append("Negative read counts found")

    return errors


def validate_sankey_data(nodes: List, links: List) -> List[str]:
    """
    Validate Sankey diagram data structure.

    Args:
        nodes: List of node dictionaries
        links: List of link dictionaries

    Returns:
        List of validation errors (empty if valid)
    """
    errors = []

    # Check nodes structure
    if not nodes:
        errors.append("No nodes in Sankey diagram")
        return errors

    for i, node in enumerate(nodes):
        if "label" not in node:
            errors.append(f"Node {i} missing 'label' field")
        if "color" not in node:
            errors.append(f"Node {i} missing 'color' field")

    # Check links structure
    if not links:
        errors.append("No links in Sankey diagram")
        return errors

    for i, link in enumerate(links):
        required_fields = ["source", "target", "value"]
        for field in required_fields:
            if field not in link:
                errors.append(f"Link {i} missing '{field}' field")

        # Validate indices
        if "source" in link and "target" in link:
            if link["source"] >= len(nodes):
                errors.append(f"Link {i} source index {link['source']} out of range (max {len(nodes)-1})")
            if link["target"] >= len(nodes):
                errors.append(f"Link {i} target index {link['target']} out of range (max {len(nodes)-1})")

            # Source index should be less than target (left to right flow)
            if link["source"] >= link["target"]:
                errors.append(f"Link {i} has source >= target ({link['source']} >= {link['target']})")

    return errors


def validate_sunburst_data(data: Dict) -> List[str]:
    """
    Validate Sunburst chart data structure.

    Args:
        data: Plotly Sunburst figure data dictionary

    Returns:
        List of validation errors (empty if valid)
    """
    errors = []

    if not data:
        errors.append("Empty Sunburst data")
        return errors

    # Check required fields
    required_fields = ["labels", "parents", "values"]
    for field in required_fields:
        if field not in data:
            errors.append(f"Missing required field: {field}")

    if errors:
        return errors

    # Check data consistency
    labels = data["labels"]
    parents = data["parents"]
    values = data["values"]

    if len(labels) != len(parents) or len(labels) != len(values):
        errors.append(f"Inconsistent data lengths: labels={len(labels)}, parents={len(parents)}, values={len(values)}")

    # Check root node exists (empty parent)
    if "" not in parents:
        errors.append("No root node found (missing empty parent)")

    # Check all parents exist as labels (except root)
    parent_set = set(parents) - {""}
    label_set = set(labels)
    orphan_parents = parent_set - label_set
    if orphan_parents:
        errors.append(f"Orphan parent references: {orphan_parents}")

    # Check values are positive
    if any(v <= 0 for v in values):
        errors.append("Non-positive values found")

    return errors


def _forget_loaded_taxonomy() -> None:
    """Drop the process's taxid mappings, and with them the database profile
    read from them, the database index, and the objects that hold either.

    ``tests/test_coverage.py`` (and others) left a collection loaded, and a
    later test that names no database then read that one's
    ``taxids_are_ncbi`` and index.
    """
    from nanometa_live.core.taxonomy import (
        database_indexer, live_mappings, taxid_mapping)
    taxid_mapping.set_mapping_collection(None)
    taxid_mapping.set_database_index(None)
    taxid_mapping._mapper = None
    database_indexer._builder = None
    live_mappings.forget_loaded_mappings()


@pytest.fixture(autouse=True)
def _reset_app_global_state():
    """Reset process-global mutable state between tests.

    The configuration service registered for the process
    (``api/config_service.set_config_service``), the watchlist service
    (``core/watchlist/service.reset_watchlist_service``) and app/utils/debounce's
    shared LRU dict persist across tests within an xdist worker; resetting
    them here makes order-dependent failures impossible, and a test that
    needs the service registers its own. Imports are lazy so this fixture
    stays free for the non-dash unit tests too. The taxonomy of the loaded
    database is reset with them (``_forget_loaded_taxonomy``).
    """
    yield
    _forget_loaded_taxonomy()
    try:
        from nanometa_live.api.config_service import set_config_service
        set_config_service(None)
    except Exception:
        pass
    try:
        from nanometa_live.core.watchlist.service import reset_watchlist_service
        reset_watchlist_service()
    except Exception:
        pass
    # A watchlist state file a test left in the sandbox would be read by the
    # next test's watchlist loads (``ensure_manager_loaded``) in place of
    # the configuration it hands in: remove it, its copies and its lock.
    for folder in (os.path.join(_HOME_SANDBOX, "data"),
                   os.path.join(_HOME_SANDBOX, "project", ".nanometa")):
        for stale in Path(folder).glob("watchlist_state*"):
            try:
                stale.unlink()
            except OSError:
                pass
    try:
        from nanometa_live.app.utils import debounce as _db
        if hasattr(_db, "reset_debounce"):
            _db.reset_debounce()
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _restore_loader_cache_capacity():
    """Put the loader cache capacities back after each test.

    ``set_cache_capacity`` only ever raises the caps (sample detection calls it
    with the detected sample count), so a test that detects a 96-sample tree
    left ``CACHE_MAX_ENTRIES`` at 438 for every later test in the worker, and
    ``tests/test_cache_capacity_scaling.py`` then read 438 where it expected
    its own floor.
    """
    from nanometa_live.core.utils import classification_loaders as cl
    from nanometa_live.core.utils import loader_utils as lu
    lu_cap = lu.CACHE_MAX_ENTRIES
    cl_cap = cl._REPORT_FRAME_CACHE_MAX
    yield
    lu.CACHE_MAX_ENTRIES = lu_cap
    cl._REPORT_FRAME_CACHE_MAX = cl_cap


class _NoProbeChecker:
    """A readiness checker that runs no probe and reports no check."""

    def check_readiness(self, config, watchlist_entries=None,
                        reload_genomes=False):
        from nanometa_live.core.workflow.readiness_checker import ReadinessReport
        return ReadinessReport()


@pytest.fixture(autouse=True)
def _fresh_readiness_service(monkeypatch):
    """Give each test its own process readiness service.

    ``get_readiness_service()`` returns one service per process, and the
    Dash gate and the server lifespan start its probe thread. Shared across
    tests it would carry one test's result into the next, and its thread
    would run the real ``ReadinessChecker`` (docker, nextflow and network
    probes) in the background of unrelated tests. Each test gets a fresh
    service whose checker runs nothing; a test that needs another checker
    constructs its own ``ReadinessService``.
    """
    from nanometa_live.viewmodels import readiness
    monkeypatch.setattr(readiness, "_service", readiness.ReadinessService(
        checker_factory=_NoProbeChecker))
    yield


# Export validation functions
__all__ = [
    "test_datasets",
    "dataset_path",
    "kraken_data_single",
    "kraken_data_medium",
    "kraken_data_high",
    "kraken_data_all",
    "sample_config",
    "sample_status",
    "validate_kraken_hierarchy",
    "validate_sankey_data",
    "validate_sunburst_data",
    "TEST_DATA_DIR",
    "DATASETS"
]
