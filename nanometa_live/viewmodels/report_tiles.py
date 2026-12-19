"""Tiles and numbers shared by the Reports page's views.

A tile (``Kpi``) carries its number and the text it shows; a quantity
without a finite number is "--", never zero. ``viewmodels.reports`` and
``viewmodels.assembly`` build their tiles here.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Optional

NO_VALUE_TEXT = "--"
NOT_PRODUCED = "Not produced"


@dataclass(frozen=True)
class Kpi:
    """One tile: ``value`` the number (None: not stated), ``text`` what the
    tile shows ("--" without a value). ``estimated`` marks a figure the
    pipeline estimated from file size."""
    key: str
    label: str
    value: Optional[float]
    text: str
    estimated: bool = False


def quantity_value(value: Any) -> Optional[float]:
    """``value`` as a finite float, or None."""
    if isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def format_quantity(value: Any, suffix: str = "", nd: int = 1) -> str:
    """The text of a tile: thousands separated without decimals from 1,000,
    else ``nd`` decimals; "--" without a finite number."""
    v = quantity_value(value)
    if v is None:
        return NO_VALUE_TEXT
    if v >= 1000:
        return f"{v:,.0f}{suffix}"
    return f"{v:.{nd}f}{suffix}"


def kpi(key: str, label: str, value: Any, suffix: str = "", nd: int = 1,
        estimated: bool = False) -> Kpi:
    """A tile of ``value``, its text by ``format_quantity``."""
    return Kpi(key=key, label=label, value=quantity_value(value),
               text=format_quantity(value, suffix, nd), estimated=estimated)


def int_or_none(value: Any) -> Optional[int]:
    """``value`` rounded to an integer, or None without a finite number."""
    v = quantity_value(value)
    return int(round(v)) if v is not None else None


def as_mapping(value: Any) -> Mapping[str, Any]:
    """``value`` when it is a mapping, else an empty one."""
    return value if isinstance(value, Mapping) else {}
