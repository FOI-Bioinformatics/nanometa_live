"""On-demand validation must launch Nextflow with the offline environment.

``NextflowManager._build_nextflow_env`` is where every offline guarantee for a
pipeline run lives: ``NXF_OFFLINE``, ``NXF_PLUGINS_PATH`` (the variable that
actually suppresses the plugin-registry probe), ``NXF_CONDA_CACHEDIR`` and
``NXF_SINGULARITY_CACHEDIR``. The on-demand launcher once started its own
``nextflow run`` without it, so on an air-gapped field machine that run
reached for the plugin registry and the container registry and failed, while
the main pipeline worked.
"""

from unittest.mock import patch

import pytest

from nanometa_live.core.workflow.on_demand_validator import ValidationFailed
from tests.on_demand_rig import Rig

pytestmark = pytest.mark.unit


@pytest.fixture
def rig(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    plugins = tmp_path / "nextflow_plugins"
    (plugins / "nf-schema-2.6.1").mkdir(parents=True)
    images = tmp_path / "pipeline_containers"
    images.mkdir()
    rig.config.update(
        offline_mode=True, nxf_plugins_dir=str(plugins),
        nxf_singularity_cachedir=str(images), pipeline_profile="singularity")
    rig.genome(263)
    return rig


def test_subprocess_receives_offline_env(rig):
    rig.validate()
    env = rig.launch()["env"]
    # The literal string: the Nextflow bash launcher compares it by string
    # equality.
    assert env["NXF_OFFLINE"] == "true"
    assert env["NXF_PLUGINS_PATH"] == rig.config["nxf_plugins_dir"]
    assert env["NXF_SINGULARITY_CACHEDIR"] == rig.config["nxf_singularity_cachedir"]


def test_an_environment_that_cannot_be_built_is_a_failure(rig):
    """``_build_nextflow_env`` raises RuntimeError in offline mode when a
    configured conda cache is missing (bug audit 2026-11-08, finding 3). Its
    message names the cache's path, so it goes to the log, not the
    sentence."""
    with patch("nanometa_live.core.workflow.on_demand_validator."
               "NextflowManager._build_nextflow_env",
               side_effect=RuntimeError("conda cache missing: /field/conda")):
        with pytest.raises(ValidationFailed) as failed:
            rig.validate()
    assert "environment is not complete" in failed.value.sentence
    assert "/" not in failed.value.sentence
    (log,) = rig.failure_logs()
    assert "conda cache missing: /field/conda" in log.read_text()
    assert rig.launch() is None and rig.cumulative() is None
