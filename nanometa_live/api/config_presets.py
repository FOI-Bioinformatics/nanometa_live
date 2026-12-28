"""What the configuration service decides without its state: preset names,
folder comparisons and the folder Open Results shows (plan 4b; split from
``api/config_service.py``, which re-exports the public names).

Imports no web framework.
"""

import datetime
import re
from typing import Any, Dict, Mapping, Optional, Tuple

from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.viewmodels.configuration_apply import ConfigRefusal
from nanometa_live.viewmodels.configuration_fields import STRIP_CHARS

#: The name of the file Apply, Reset and the offline switch write, as a
#: preset name.
LAST_SESSION = "last-session"
#: The label the saved-configuration list gives it (Dash's
#: ``build_config_list_items``).
LAST_SESSION_LABEL = "Last Session (auto-saved)"
_LAST_SESSION_FILE = f"{LAST_SESSION}.yaml"

PRESET_NOT_FOUND = 'No saved configuration is named "{name}".'
PRESET_NAME_NOT_TEXT = "The configuration name must be text."
PRESET_NAME_DOTS = "The configuration name must contain a character other than a dot."
PRESET_NAME_RESERVED = ('"last-session" is the automatic save of the applied '
                        "configuration and cannot be used as a name.")
PRESET_NAME_MAX = 80
#: Characters a preset name may hold; any other becomes "_".
_PRESET_UNSAFE = re.compile(r"[^A-Za-z0-9 _.-]")
NOT_FOUND_TITLE = "Not Found"


def preset_name(text: Any) -> Tuple[Optional[str], Optional[str]]:
    """(the name a Save writes, None) or (None, the sentence refusing it).

    Blank text is Dash's default name, ``Config_<date>_<time>``. Every
    character outside ``[A-Za-z0-9 _.-]`` becomes "_", the name is cut to
    80 characters, leading dots and spaces are dropped (the listing does not
    show a hidden file) and one trailing ".yaml" is dropped. "last-session"
    in any case and a name of dots only are refused.
    """
    if not isinstance(text, str):
        return None, PRESET_NAME_NOT_TEXT
    name = text.strip(STRIP_CHARS) or (
        f"Config_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}")
    name = _PRESET_UNSAFE.sub("_", name)[:PRESET_NAME_MAX].strip(" ")
    if name.lower().endswith(".yaml"):
        name = name[:-len(".yaml")].rstrip(" ")
    if not name.strip(". "):
        return None, PRESET_NAME_DOTS
    name = name.lstrip(". ")
    if name.lower() == LAST_SESSION:
        return None, PRESET_NAME_RESERVED
    return name, None


def _default_configs_dir(config: Mapping[str, Any]) -> str:
    from nanometa_live.core.utils.paths import NanometaPaths
    return str(NanometaPaths.from_config(config).configs)


#: The folder fields a running analysis keeps (``RUNNING_RUN_PATH_KEYS``
#: without the computed folder, which no field edits).
_KEPT_FOLDER_FIELDS = ("nanopore_output_directory", "results_dir_override")


def _path_text(value: Any) -> str:
    """A folder value as a normalised path; "" for no text."""
    from nanometa_live.core.utils.path_utils import normalise_path
    return normalise_path(value) if isinstance(value, str) else ""


def _same_path(a: Any, b: Any) -> Optional[bool]:
    """Whether two folder values name the same path once normalised; None
    when ``b`` names none (nothing to compare with)."""
    other = _path_text(b)
    if not other:
        return None
    return _path_text(a) == other


def _without_offline(config: Mapping[str, Any]) -> Dict[str, Any]:
    """``config`` without its offline flag (what the offline switch
    changes)."""
    return {k: v for k, v in config.items() if k != "offline_mode"}


def _viewed_folder(config: Mapping[str, Any]) -> Optional[str]:
    """The folder Open Results is showing (visualization-only, with
    ``main_dir`` driving the pages), which Reset keeps; else None."""
    main_dir = config.get("main_dir")
    if (config.get("visualization_only") and main_dir
            and resolve_outdir_for_fingerprint(config) == main_dir):
        return main_dir
    return None


def _not_found(name: Any) -> ConfigRefusal:
    return ConfigRefusal(title=NOT_FOUND_TITLE,
                         message=PRESET_NOT_FOUND.format(name=name),
                         level="warning", fields={})
