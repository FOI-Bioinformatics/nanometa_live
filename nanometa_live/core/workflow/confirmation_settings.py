"""The confirmation settings a run's results were made with.

Every setting of the confirmation testing (thresholds, e-value, identity,
preset, mapping quality, consensus) is an input of the pipeline's validation
tasks. An on-demand validation names every validated organism of the run
again, and only tasks with equal inputs are served from Nextflow's cache: a
launch with other settings computes the earlier organisms again and publishes
them over the run's files. It therefore sends what the main launch sent,
``parameter_mapping.confirmation_params``, of the settings the run recorded in
``.nanometa.run.json``; a setting the run did not record is the
configuration's. A changed setting acts on confirmation testing from the next
run on.

Dash and the API import this: no pydantic and nothing from ``api/``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple

from nanometa_live.core.config.parameter_mapping import confirmation_params
from nanometa_live.core.utils.atomic_write import atomic_write_json

#: The configuration keys of these settings with their names in a sentence;
#: ``BackendManager`` records them with each run.
CONFIRMATION_SETTING_KEYS: Tuple[Tuple[str, str], ...] = (
    ("validation_identity_threshold", "Validation identity"),
    ("e_val_cutoff", "BLAST e-value"),
    ("validation_hit_rate_threshold", "Validation hit rate"),
    ("minimap2_min_mapq", "Alignment confidence (MAPQ)"),
    ("minimap2_preset", "Minimap2 preset"),
    ("generate_consensus", "Generate consensus"),
    ("consensus_min_depth", "Consensus minimum depth"),
)

#: The parameter each setting is sent as, for comparing two launches. The
#: identity is sent twice (BLAST takes it rounded).
_PARAM_OF = {"e_val_cutoff": "blast_evalue"}

#: The parameters file of a launch, in ``<results>/on_demand_validation/``.
LAUNCH_FILENAME = "confirmation_params.launch.json"


def _run_config(results_dir: str, config: Mapping[str, Any]) -> Dict[str, Any]:
    """``config`` with the confirmation settings the run recorded. One
    recorded as empty was not in the run's configuration, so the main launch
    sent its default, as it does for a missing key."""
    from nanometa_live.core.workflow.backend_manager import BackendManager
    record = BackendManager.read_run_metadata(str(results_dir)) or {}
    recorded = record.get("analysis_settings")
    merged = dict(config)
    if not isinstance(recorded, dict):
        return merged
    for key, _label in CONFIRMATION_SETTING_KEYS:
        if key in recorded:
            merged.pop(key, None)
            if recorded[key] is not None:
                merged[key] = recorded[key]
    return merged


def confirmation_off(results_dir: str, config: Mapping[str, Any]) -> bool:
    """Whether the run in ``results_dir`` was started without confirmation
    testing: as it recorded, else as ``config`` says (on by default)."""
    from nanometa_live.core.workflow.backend_manager import BackendManager
    record = BackendManager.read_run_metadata(str(results_dir)) or {}
    recorded = record.get("analysis_settings")
    asked = (recorded.get("blast_validation")
             if isinstance(recorded, dict) else None)
    if asked is None:
        asked = config.get("blast_validation", True)
    return not asked


def run_confirmation_params(results_dir: str,
                            config: Mapping[str, Any]) -> Dict[str, Any]:
    """The parameters an on-demand validation in ``results_dir`` is given."""
    return confirmation_params(_run_config(results_dir, config))


def write_params_file(folder: Path, results_dir: str,
                      config: Mapping[str, Any]) -> Path:
    """Write those parameters for a launch; a file, because a value on the
    command line arrives as a text. Raises ``OSError``."""
    path = Path(folder) / LAUNCH_FILENAME
    atomic_write_json(path, run_confirmation_params(results_dir, config))
    return path


def changed_settings(results_dir: str, config: Mapping[str, Any]
                     ) -> List[Tuple[str, Any, Any]]:
    """(name, the run's value, the present one) of each confirmation setting
    that a main launch would now send with another value."""
    then = run_confirmation_params(results_dir, config)
    now = confirmation_params(dict(config))
    changed = []
    for key, label in CONFIRMATION_SETTING_KEYS:
        param = _PARAM_OF.get(key, key)
        if param == "consensus_min_depth" and not then["generate_consensus"]:
            continue          # not used by this validation
        if then[param] != now[param]:
            changed.append((label, then[param], now[param]))
    return changed
