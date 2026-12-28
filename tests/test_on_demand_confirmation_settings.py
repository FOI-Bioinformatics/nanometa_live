"""An on-demand validation checks by the rule the run's results were made by
(final review of plan 4g, A-I1, ruling R29).

The pipeline runs every validated organism of the run again unless Nextflow's
cache serves it, and publishes over the run's files. With other settings than
the run's, the check of one organism changed the results of all the others.
"""

import json

import pytest

from nanometa_live.core.config import parameter_mapping as pm
from nanometa_live.core.config.config_loader import default_config
from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.core.workflow.confirmation_settings import (
    changed_settings, run_confirmation_params)
from nanometa_live.viewmodels import on_demand
from tests.on_demand_rig import Rig

pytestmark = pytest.mark.unit

#: The settings of an amplicon run, none of them a default.
RUN = {"validation_identity_threshold": 80, "e_val_cutoff": 1e-5,
       "minimap2_min_mapq": 20, "minimap2_preset": "map-hifi",
       "validation_hit_rate_threshold": 0.4, "generate_consensus": True,
       "consensus_min_depth": 5}


@pytest.fixture
def rig(tmp_path, monkeypatch):
    rig = Rig(tmp_path, monkeypatch)
    rig.genome(263)
    rig.classified()
    return rig


def _handed(rig):
    with open(rig.flag("-params-file"), encoding="utf-8") as fh:
        return json.load(fh)


def _same(a, b):
    """Equal with equal types: Nextflow's cache tells 90 from 90.0."""
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _run_with(rig, settings):
    """A run made with ``settings``, as the backend records it."""
    rig.config.update(settings)
    BackendManager.write_run_metadata(str(rig.results), rig.config)


def _main_launch(config):
    """What the main launch sends the validation for ``config``."""
    return {k: v for k, v in pm._validation_params(config, True, True).items()
            if k not in ("run_validation", "blast_validation",
                         "validation_method")}


@pytest.mark.parametrize("settings", [{}, RUN])
def test_the_launch_sends_what_the_main_launch_sends(rig, settings):
    rig.config.update(settings)
    rig.validate()
    _same(_handed(rig), _main_launch(rig.config))
    # A value on the command line would win over the file and be a text.
    assert not {f"--{key}" for key in _handed(rig)} & set(rig.launch()["argv"])


def test_the_runs_recorded_settings_win_over_changed_ones(rig):
    _run_with(rig, RUN)
    expected = _main_launch(rig.config)
    rig.config.update(default_config_settings())
    rig.validate()
    _same(_handed(rig), expected)


def default_config_settings():
    defaults = default_config()
    return {key: defaults.get(key) for key in RUN if key in defaults}


def test_a_setting_the_run_did_not_record_is_the_configurations(rig):
    """Runs made before the preset and the hit rate were recorded."""
    _run_with(rig, RUN)
    path = rig.results / BackendManager.RUN_METADATA_FILENAME
    record = json.loads(path.read_text())
    for key in ("minimap2_preset", "validation_hit_rate_threshold"):
        del record["analysis_settings"][key]
    path.write_text(json.dumps(record))
    rig.config.update(minimap2_preset="map-pb",
                      validation_hit_rate_threshold=0.6,
                      minimap2_min_mapq=0)
    params = run_confirmation_params(str(rig.results), rig.config)
    assert (params["minimap2_preset"], params["validation_hit_rate_threshold"],
            params["minimap2_min_mapq"]) == ("map-pb", 0.6, 20)


def test_every_setting_of_the_validation_is_recorded(rig):
    """A parameter the main launch gains must be recorded with the run."""
    _run_with(rig, RUN)
    recorded = BackendManager.read_run_metadata(
        str(rig.results))["analysis_settings"]
    assert {key: recorded.get(key) for key in RUN} == RUN
    _same(pm.confirmation_params(recorded), _main_launch(rig.config))


def test_a_damaged_record_gives_the_configurations_settings(rig):
    for text in ("{", "[]", '{"analysis_settings": 3}'):
        (rig.results / BackendManager.RUN_METADATA_FILENAME).write_text(text)
        _same(run_confirmation_params(str(rig.results), rig.config),
              _main_launch(rig.config))
        assert changed_settings(str(rig.results), rig.config) == []


# -- what the dialogs say ------------------------------------------------------

def _note(rig, **changed):
    return on_demand.gather_on_demand(dict(rig.config, **changed), {}).note


def test_the_offer_says_when_the_settings_have_changed_since_the_run(rig):
    assert _note(rig) is None                        # nothing recorded
    _run_with(rig, RUN)
    assert _note(rig) is None
    assert _note(rig, validation_identity_threshold=80.0) is None
    note = _note(rig, validation_identity_threshold=90.0, minimap2_min_mapq=30)
    assert note == (
        "This validation uses the settings the run was made with, not the "
        "present ones: Validation identity 80 (now 90), Alignment confidence "
        "(MAPQ) 20 (now 30).")
    assert "Generate consensus on (now off)" in _note(
        rig, generate_consensus=False)
    # What confirmation testing does not read is not its concern.
    assert _note(rig, kraken2_confidence=0.9, validation_method="both") is None


def test_a_refused_validation_states_its_reason_only(rig):
    _run_with(rig, RUN)
    offer = on_demand.gather_on_demand(
        dict(rig.config, minimap2_min_mapq=1), {"running": True})
    assert offer.reason and offer.note is None
