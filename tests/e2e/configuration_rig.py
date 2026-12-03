"""The configuration server of the browser tests of plan 4b Task 9, built on
4a's run-control harness (tests/e2e/fake_workflow.py).

``RecordingWorkflow`` is a ``FakeWorkflow`` that keeps every configuration
``BackendManager`` launched (the ``config.json`` its ``setup`` reads), so a
test can say what a Start sent to the pipeline. ``configuration_config``
builds a configuration whose results folder is derived from the run name
(no override), so a change of the run name moves the next run, as on a real
installation; with ``configured=False`` it names no input folder and no
database, as a fresh installation does. ``input_folder`` and
``kraken_database`` make the folders an Apply can name: an input folder
with one barcode, and a database directory holding the three files
``check_kraken_db`` asks for, each non-empty.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .fake_workflow import FakeWorkflow

CONFIGURATION_RUN_NAME = "E2E configuration"


class RecordingWorkflow(FakeWorkflow):
    """A ``FakeWorkflow`` that records each launched configuration."""

    def __init__(self, data_dir: str):
        super().__init__(data_dir)
        self.launched: List[Dict[str, Any]] = []

    def setup(self, config_path: str):
        with open(config_path, encoding="utf-8") as handle:
            self.launched.append(json.load(handle))
        return super().setup(config_path)


def input_folder(root: Path, name: str) -> Path:
    """A folder of reads in by_barcode layout: ``<name>/barcode01/reads.fastq``."""
    folder = root / name
    (folder / "barcode01").mkdir(parents=True, exist_ok=True)
    (folder / "barcode01" / "reads.fastq").write_text("@r1\nACGT\n+\nIIII\n")
    return folder


def kraken_database(root: Path, name: str) -> Path:
    """A directory that passes ``check_kraken_db`` (three non-empty files)."""
    from nanometa_live.core.utils.kraken_utils import KRAKEN_REQUIRED_FILES
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    for required in KRAKEN_REQUIRED_FILES:
        (folder / required).write_bytes(b"not a real database\n")
    return folder


def pipeline_checkout(root: Path) -> Path:
    """A folder Dash's Apply accepts as a local pipeline checkout (Dash sends
    every field, so it checks the location on each Apply); the fake
    workflow never reads it."""
    folder = root / "pipeline"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "main.nf").write_text("// not a pipeline: the fake workflow runs nothing\n")
    (folder / "nextflow.config").write_text("// not a pipeline\n")
    return folder


def configuration_config(root: Path, watchlist: Optional[Path] = None, *,
                         configured: bool = True) -> Dict[str, Any]:
    """A configuration a Start can launch once it names an input folder and a
    database; the results folder is the one derived from the run name. It
    starts from the defaults, as a configuration loaded at boot does
    (``ConfigLoader`` merges them), so Dash's form opens unmodified."""
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    from nanometa_live.core.config.config_loader import default_config
    config: Dict[str, Any] = default_config()
    config.update({
        "analysis_name": CONFIGURATION_RUN_NAME,
        "results_dir_override": "",
        "nanopore_output_directory": "",
        "kraken_db": "",
        "sample_handling": "by_barcode",
        "processing_mode": "batch",
        "pipeline_source": str(pipeline_checkout(root)),
        "pipeline_profile": "conda",
        "auto_report": False,
        # Offline: Dash's pipeline-source picker then lists its fallback
        # branches instead of asking api.github.com (github_branches.py).
        "offline_mode": True,
        "data_dir": str(root / "data"),
        "project_dir": str(root / "project"),
    })
    if configured:
        config["nanopore_output_directory"] = str(input_folder(root, "inbox"))
        config["kraken_db"] = str(kraken_database(root, "kraken_db"))
    results = resolve_run_outdir(config)
    config["results_output_directory"] = results
    config["main_dir"] = results
    if watchlist is not None:
        config["watchlist"] = {"custom_files": [str(watchlist)]}
    return config


def recording_backend(data_dir: str):
    """A real ``BackendManager`` whose workflow manager is a ``RecordingWorkflow``."""
    from nanometa_live.core.workflow.backend_manager import BackendManager
    backend = BackendManager(data_dir)
    workflow = RecordingWorkflow(data_dir)
    backend.workflow_manager = workflow
    return backend, workflow
