"""The CSV files of the Validation page: the rows of a view, or the state of
a view without rows.

One definition for the sequence-matching export (``validation.validation_csv``)
and the coverage export (``validation_coverage.coverage_csv``, V18 of plan
3f): the columns are the Store's fields in first-appearance order, and the
measured values and the species come from the view's row, so a value not
measured is an empty cell, never 0 (V10 of plan 3e), and the species is the
name the screen shows. Plain functions with no web-framework imports.
"""
from __future__ import annotations

import csv
import io
from typing import Any, Callable, Dict, Sequence


def csv_values(r: Any) -> Dict[str, Any]:
    """The cells the export takes from a ``ValidationRow``: not measured is
    None (an empty cell), the read alignment a percentage, the species the
    name the screen shows. Every measured column of the parser that writes
    0 for "absent" is among them (the depth, the alignment and reference
    lengths), and "concentrated" is not measured when the genome breadth it
    is judged from was not (S-I1 of the final review of plan 3f)."""
    from nanometa_live.viewmodels.validation import _measured
    breadth = None if r.read_alignment is None else round(r.read_alignment * 100, 1)
    return {"species": r.species, "total_reads": r.total_reads,
            "percent_validated": r.percent_validated,
            "percent_identity_mean": r.identity_mean, "percent_identity_min": r.identity_min,
            "percent_identity_max": r.identity_max, "coverage_breadth": breadth,
            "alignment_length_mean": r.alignment_length_mean,
            "reference_length": r.reference_length,
            "coverage_depth_mean": _measured(r.store.get("coverage_depth_mean")),
            "coverage_concentrated": (None if r.genome_breadth is None
                                      else r.coverage_concentrated)}


def coverage_csv_values(r: Any) -> Dict[str, Any]:
    """``csv_values`` and the mean MAPQ of a coverage-class row (None, an
    empty cell, when its result carried none)."""
    return {**csv_values(r), "avg_mapq": r.avg_mapq}


def _place(columns: list, name: str) -> None:
    """Insert ``name`` after the nearest column that precedes it among a
    validation result's fields (the Store's order), else at the end."""
    from nanometa_live.core.parsers.blast_validation_parser import ValidationResult
    order = list(ValidationResult.__dataclass_fields__)
    if name in order:
        for prev in reversed(order[:order.index(name)]):
            if prev in columns:
                columns.insert(columns.index(prev) + 1, name)
                return
    columns.append(name)


def rows_csv(rows: Sequence[Any],
             values: Callable[[Any], Dict[str, Any]] = csv_values) -> str:
    """The CSV of ``rows`` (``ValidationRow``, at least one): the Store's
    fields of the rows in first-appearance order, a species column after the
    taxid where the Store had none, the cells of ``values`` from the row (a
    column of ``values`` the Store does not hold takes its place in a
    validation result's field order, as Dash's export had it)."""
    import pandas as pd
    columns: list = []
    for r in rows:
        columns += [k for k in r.store if k not in columns]
    if "species" not in columns:
        columns.insert(columns.index("taxid") + 1 if "taxid" in columns else 0, "species")
    from_row = [values(r) for r in rows]
    for k in from_row[0]:
        if k not in columns:
            _place(columns, k)
    df = pd.DataFrame([dict(r.store) for r in rows], columns=columns)
    for column in from_row[0]:
        df[column] = pd.Series([v[column] for v in from_row], dtype=object)
    return df.to_csv(index=False)


def state_csv(state: str, message: str) -> str:
    """The CSV of a view without rows: its state and its message."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(("state", "message"))
    writer.writerow((state, message))
    return buffer.getvalue()
