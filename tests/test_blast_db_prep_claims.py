"""Preparing BLAST databases must not report success over nothing.

Two defects, both the campaign's recurring shape -- a reassuring conclusion
that was not earned. Found 2026-07-29.

1. `build_missing_blast_dbs` computed `missing_blast` as the genomes that
   lack a database. With no genomes downloaded at all that list is empty, so
   the vacuous "every genome has a database" rendered as

       All BLAST databases already built    [Complete]

   in green -- identical to a fully prepared system. An operator preparing a
   deployment in the documented order (download genomes, then build BLAST
   databases) who clicked Build first would be told the step was done.

2. `download_missing_genomes` builds BLAST databases for what it downloaded,
   then decided its badge on `failed`, which counted download failures only.
   Every download succeeding while every BLAST build failed reported
   "Complete" in green.

Both matter for the same reason: a genome with no BLAST database cannot be
validated against, and confirmatory validation is what turns a Kraken2 hit
into a reportable detection. The failure would surface as a validation that
could not run, on a field machine, after the green badge.
"""

from __future__ import annotations

from unittest.mock import patch

import dash
import pytest

pytestmark = pytest.mark.unit


def _fn(output_id, input_contains):
    from nanometa_live.app.tabs import preparation_tab
    from tests.dash_test_utils import get_callback_fn

    app = dash.Dash(__name__, suppress_callback_exceptions=True)
    preparation_tab.register_preparation_callbacks(app)
    return get_callback_fn(app, output_id, input_contains=input_contains)


def _badge(progress_tuple):
    badge = progress_tuple[4]
    return str(getattr(badge, "children", badge))


def _log(progress_tuple):
    return " ".join(str(e) for e in progress_tuple[3])


class _Preparer:
    """Stands in for MobileLabPreparer: each stage answers the record
    ``outcomes`` names (since plan 4e both cards run the stages)."""

    outcomes = {}

    def __init__(self, *args, **kwargs):
        pass

    def run_stage(self, stage, **kwargs):
        return _Preparer.outcomes[stage.value]


def _with_stages(**outcomes):
    _Preparer.outcomes = outcomes
    return patch(
        "nanometa_live.core.workflow.mobile_lab_preparer.MobileLabPreparer",
        _Preparer)


class TestBuildingOverNoGenomes:
    """Defect 1: vacuous completeness."""

    def _run(self, built, present):
        from nanometa_live.core.workflow.preparation_records import blast_record

        fn = _fn("blast-build-complete", "blast-build-request")
        seen = []
        # The callback refuses to start without makeblastdb on PATH. That is
        # correct behaviour and has its own test below, but leaving it to the
        # environment made these three assertions pass on a developer machine
        # with BLAST+ installed and fail on CI, which has none -- they never
        # reached the branch they were written for. Pin the tool as present.
        with patch(
            "shutil.which",
            return_value="/usr/bin/makeblastdb",
        ), _with_stages(build_blast_dbs=blast_record(built, present, [])):
            fn(lambda v: seen.append(v), 1, {}, [])
        return seen[-1]

    def test_a_missing_makeblastdb_is_reported_as_an_error(self):
        """The environment dependence the other tests patch away.

        Asserted here rather than left implicit, so patching `shutil.which`
        above cannot quietly disable a real guard.
        """
        fn = _fn("blast-build-complete", "blast-build-request")
        seen = []
        with patch(
            "shutil.which",
            return_value=None,
        ):
            fn(lambda v: seen.append(v), 1, {}, [])
        assert _badge(seen[-1]) == "Error"
        assert "BLAST+" in _log(seen[-1])

    def test_no_genomes_is_not_complete(self):
        last = self._run(0, 0)
        assert "Complete" not in _badge(last), (
            "with no reference genomes present the system cannot validate "
            "anything; reporting the BLAST step complete tells the operator "
            "the opposite"
        )
        assert _badge(last) == "No genomes"

    def test_no_genomes_says_what_to_do(self):
        assert "download genomes first" in _log(self._run(0, 0)).lower()

    def test_genomes_all_having_databases_is_genuinely_complete(self):
        """Control: the real all-clear must survive."""
        last = self._run(0, 2)
        assert "Complete" in _badge(last)
        assert "2 already present" in _log(last)


class TestDownloadDoesNotHideBlastFailures:
    """Defect 2: the Complete badge counted downloads only."""

    def _run(self, built):
        """One genome missing; it downloads fine; `built` databases result."""
        from nanometa_live.core.workflow.preparation_records import (
            blast_failure_detail, blast_record, genomes_fetched)

        fn = _fn("genome-download-complete", "genome-download-all-request")
        failures = [] if built else [
            blast_failure_detail("Francisella tularensis", "")]
        seen = []
        with _with_stages(
                download_genomes=genomes_fetched(1, 0),
                build_blast_dbs=blast_record(
                    built, 0, failures,
                    failed_species=[] if built else ["Francisella tularensis"])):
            fn(lambda v: seen.append(v), 1, {},
               [{"taxid": 263, "name": "Francisella tularensis"}])
        return seen[-1]

    def test_a_failed_blast_build_is_not_complete(self):
        last = self._run(built=0)
        assert "Complete" not in _badge(last), (
            "the download succeeded but produced no BLAST database, so the "
            "genome still cannot be validated against"
        )
        assert "1 failed" in _badge(last)
        assert "Francisella tularensis" in _log(last)

    def test_a_successful_build_is_complete(self):
        """Control."""
        assert "Complete" in _badge(self._run(built=1))
