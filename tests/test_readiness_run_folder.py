"""Readiness checks the folder the next Start writes to (2026-12-16).

``results_output_directory`` is written only at Start. The output folder
and disk space checks read it alone, so on the 96-barcode live run, with a
results folder override set and no Start yet, both read "No output
directory configured", and the low-disk floor, which blocks Start, was
never checked. They now resolve the folder as every launch does
(``resolve_run_outdir``), and the readiness fingerprint carries the keys
that folder is resolved from.
"""

from collections import namedtuple
from unittest.mock import patch

import pytest

from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
from nanometa_live.core.workflow import readiness_checker as rc
from nanometa_live.core.workflow.readiness_checker import (
    ReadinessChecker,
    Severity,
)
from nanometa_live.viewmodels.readiness import readiness_fingerprint

pytestmark = pytest.mark.unit

_Usage = namedtuple("_Usage", "total used free")


def test_an_override_set_before_a_first_start_is_checked(tmp_path):
    folder = tmp_path / "run96"
    config = {"results_dir_override": str(folder)}
    result = ReadinessChecker()._check_output_directory(config)
    assert result.passed is True
    assert result.message == "Output directory will be created: run96"


def test_without_an_override_the_derived_folder_is_checked(tmp_path):
    # The app makes <project>/results at boot (NanometaPaths.ensure_dirs).
    (tmp_path / "results").mkdir()
    config = {"project_dir": str(tmp_path), "analysis_name": "Field day"}
    result = ReadinessChecker()._check_output_directory(config)
    assert result.passed is True
    assert result.message.endswith(
        resolve_run_outdir(config).rsplit("/", 1)[-1])


def test_the_run_folder_wins_over_a_folder_of_an_earlier_start(tmp_path):
    earlier = tmp_path / "earlier"
    earlier.mkdir()
    config = {"results_output_directory": str(earlier),
              "results_dir_override": str(tmp_path / "next")}
    result = ReadinessChecker()._check_output_directory(config)
    assert result.message == "Output directory will be created: next"


def test_the_low_disk_floor_is_checked_before_a_first_start(tmp_path):
    from nanometa_live.core.utils.disk_space import LOW_DISK_FLOOR_GB

    config = {"results_dir_override": str(tmp_path / "run96")}
    low = int((LOW_DISK_FLOOR_GB / 2) * 1024 ** 3)
    with patch.object(rc.shutil, "disk_usage",
                      return_value=_Usage(10 ** 12, 10 ** 12 - low, low)) as usage:
        result = ReadinessChecker()._check_disk_space(config)
    assert usage.call_args.args[0] == str(tmp_path)
    assert result.passed is False
    assert result.severity == Severity.CRITICAL


def test_no_configuration_still_says_no_folder():
    result = ReadinessChecker()._check_output_directory({})
    assert result.passed is False
    assert result.message == "No output directory configured"


@pytest.mark.parametrize("key", [
    "results_dir_override", "analysis_name", "project_dir"])
def test_the_fingerprint_follows_the_keys_the_folder_comes_from(key):
    base = {"kraken_db": "/db", "results_dir_override": "/a",
            "analysis_name": "one", "project_dir": "/p"}
    changed = dict(base, **{key: "/other"})
    assert readiness_fingerprint(base) != readiness_fingerprint(changed)
