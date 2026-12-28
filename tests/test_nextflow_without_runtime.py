"""Nextflow whose launcher has no runtime jar for this account.

The get.nextflow.io launcher keeps its runtime jar under
``$NXF_HOME/framework/<version>/`` (``~/.nextflow`` by default) and downloads
it when that folder has none. On the air-gapped rig of 2026-12-21, run as an
ordinary user while Nextflow had been installed by root, ``nextflow -version``
printed "Downloading nextflow dependencies" and no version. The import then
warned "Could not determine the field machine's Nextflow version (unknown)",
the doctor read "version not readable" with the advice to run the command by
hand, and readiness would have read "Could not parse", a warning that does not
block Start, although no run could start. Each now names the cause.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from nanometa_live.cli import doctor as doctor_mod
from nanometa_live.cli import prepare as cli
from nanometa_live.core.workflow import bundle_manager as bm
from nanometa_live.core.workflow.nextflow_launcher import NO_RUNTIME
from nanometa_live.core.workflow.readiness_checker import (
    ReadinessChecker,
    Severity,
)

pytestmark = pytest.mark.unit

#: What the launcher printed on the rig (stdout, exit 1, offline).
LAUNCHER_OUTPUT = (
    "Downloading nextflow dependencies. It may require a few seconds, "
    "please wait .. \n"
    "ERROR: Cannot download nextflow required file -- make sure you can "
    "connect to the internet\n\n"
    "Alternatively you can try to download this file:\n"
    "    https://www.nextflow.io/releases/v26.10.8/nextflow-26.10.8-one.jar\n\n"
    "and save it as:\n"
    "    /home/field/.nextflow/framework/26.10.8/nextflow-26.10.8-one.jar\n"
)


def _launcher(stdout=LAUNCHER_OUTPUT, returncode=1):
    return MagicMock(stdout=stdout, stderr="", returncode=returncode)


def test_the_version_check_names_a_missing_runtime():
    with patch.object(bm.shutil, "which", return_value="/usr/bin/nextflow"), \
         patch("subprocess.run", return_value=_launcher()):
        assert bm._get_nextflow_version() == NO_RUNTIME


def test_the_import_warning_names_the_cause():
    manifest = {"min_versions": {"nextflow": "26.10.8"},
                "tool_versions": {"nextflow": "26.10.8 build 15536"}}
    report = {"warnings": []}
    manager = bm.BundleManager.__new__(bm.BundleManager)
    with patch.object(bm, "_get_nextflow_version", return_value=NO_RUNTIME), \
         patch.object(bm.BundleManager, "_collect_tool_versions",
                      return_value={"nextflow": NO_RUNTIME}):
        manager._verify_tool_versions(manifest, report)
    text = " ".join(report["warnings"])
    assert "runtime jar" in text
    assert "framework" in text
    # One statement of the cause, not a second "is no runtime jar locally".
    assert not any("locally" in w for w in report["warnings"]), report


def test_readiness_is_critical_without_a_runtime():
    with patch(
        "nanometa_live.core.workflow.readiness_checker.subprocess.run",
        return_value=_launcher(),
    ):
        result = ReadinessChecker()._check_nextflow_version()
    assert result.passed is False
    assert result.severity == Severity.CRITICAL
    assert "runtime" in result.message
    assert "framework" in result.details


class _Args:
    def __init__(self, **kw):
        self.home = kw.get("home")
        self.pipeline = kw.get("pipeline")
        self.config = None


def test_the_doctor_names_a_missing_runtime(tmp_path, capsys):
    home = tmp_path / "home"
    home.mkdir()
    args = _Args(home=str(home))
    cli._ensure_data_dirs(args)

    def fake_which(name):
        return "/usr/bin/nextflow" if name == "nextflow" else None

    with patch.object(doctor_mod.shutil, "which", side_effect=fake_which), \
         patch.object(doctor_mod, "_java_runtime_available",
                      return_value=(True, 'openjdk version "21"')), \
         patch.object(bm, "_get_nextflow_version", return_value=NO_RUNTIME):
        with pytest.raises(SystemExit) as exc:
            cli._doctor(args)
    out = capsys.readouterr().out
    assert exc.value.code == 1
    assert "no runtime jar" in out
    assert "framework" in out
    assert "version not readable" not in out


def test_the_module_is_the_one_definition():
    """The three readers share one pattern and one remedy."""
    root = Path(__file__).resolve().parent.parent / "nanometa_live"
    hits = [p for p in root.rglob("*.py")
            if "Downloading nextflow dependencies" in p.read_text()]
    assert [p.name for p in hits] == ["nextflow_launcher.py"]
