"""An entry's editable fields (plan 4d).

The values the edit dialog opens with (``entry_values``), their comparison
form (``_norm_value``) and the check of an edit's or a new custom species'
fields (``_checked_fields``). ``nanometa_live.core.watchlist.service``
imports ``entry_values`` from here.

This module imports no pydantic and no ``nanometa_live.api`` module: the
Dash app imports it.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional, Tuple

from nanometa_live.core.watchlist.add_checks import positive_int
from nanometa_live.core.watchlist.watchlist_manager import (
    EDITABLE_FIELDS,
    WatchlistEntry,
    normalize_organism_type,
)

_THREATS = ("critical", "high", "moderate", "low")
_TEXT_FIELDS = ("common_name", "notes", "annotation")


def entry_values(entry: WatchlistEntry) -> Dict[str, Any]:
    """An entry's editable values in the form the edit dialog sends."""
    return {
        "common_name": entry.common_name or "",
        "threat_level": entry.threat_level.value,
        "bsl_level": entry.bsl_level.value if entry.bsl_level else None,
        "alert_threshold": entry.alert_threshold,
        "notes": entry.notes or "",
        "organism_type": entry.organism_type,
        "annotation": entry.annotation or "",
        "enabled": bool(entry.enabled),
    }


def _norm_value(name: str, value: Any) -> Any:
    if name in _TEXT_FIELDS:
        return str(value or "").strip()
    if name == "threat_level":
        return str(value or "").strip().lower()
    if name == "bsl_level":
        from nanometa_live.core.watchlist.watchlist_manager import _bsl_level
        level = _bsl_level(value)
        return level.value if level else None
    if name == "alert_threshold":
        return positive_int(value)
    if name == "organism_type":
        return normalize_organism_type(value)
    if name == "enabled":
        return bool(value)
    return value


def _checked_fields(fields: Mapping[str, Any]) -> Tuple[Dict[str, Any], Optional[str]]:
    """The edited fields in stored form, or a sentence naming what is wrong."""
    clean: Dict[str, Any] = {}
    for name, value in (fields or {}).items():
        if name not in EDITABLE_FIELDS and name != "enabled":
            return {}, f"{name} cannot be edited."
        if name == "threat_level":
            level = str(value or "").strip().lower()
            if level not in _THREATS:
                return {}, "Threat level must be critical, high, moderate or low."
            clean[name] = level
        elif name == "bsl_level":
            if value in (None, ""):
                clean[name] = None
            else:
                from nanometa_live.core.watchlist.watchlist_manager import _bsl_level
                level = _bsl_level(value)
                if level is None:
                    return {}, "Biosafety level must be 1, 2, 3 or 4."
                clean[name] = level.value
        elif name == "alert_threshold":
            number = positive_int(value)
            if number is None:
                return {}, "Alert threshold must be a whole number of reads, 1 or more."
            clean[name] = number
        elif name == "organism_type":
            if value in (None, ""):
                clean[name] = None
            else:
                kind = normalize_organism_type(value)
                if kind is None:
                    return {}, f"{value} is not an organism type."
                clean[name] = kind
        elif name == "enabled":
            if not isinstance(value, bool):
                return {}, "enabled must be true or false."
            clean[name] = value
        else:
            clean[name] = str(value or "").strip()
    return clean, None
