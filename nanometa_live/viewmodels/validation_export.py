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
from typing import Any, Dict, Sequence


def csv_values(r: Any) -> Dict[str, Any]:
    """The cells the export takes from a ``ValidationRow``: not measured is
    None (an empty cell), the read alignment a percentage, the species the
    name the screen shows."""
    breadth = None if r.read_alignment is None else round(r.read_alignment * 100, 1)
    return {"species": r.species, "total_reads": r.total_reads,
            "percent_validated": r.percent_validated,
            "percent_identity_mean": r.identity_mean, "percent_identity_min": r.identity_min,
            "percent_identity_max": r.identity_max, "coverage_breadth": breadth}


def rows_csv(rows: Sequence[Any]) -> str:
    """The CSV of ``rows`` (``ValidationRow``, at least one): the Store's
    fields of the rows in first-appearance order, a species column after the
    taxid where the Store had none, the cells of ``csv_values`` from the
    row."""
    import pandas as pd
    columns: list = []
    for r in rows:
        columns += [k for k in r.store if k not in columns]
    if "species" not in columns:
        columns.insert(columns.index("taxid") + 1 if "taxid" in columns else 0, "species")
    df = pd.DataFrame([dict(r.store) for r in rows], columns=columns)
    from_row = [csv_values(r) for r in rows]
    for column in from_row[0]:
        if column in df.columns:
            df[column] = pd.Series([v[column] for v in from_row], dtype=object)
    return df.to_csv(index=False)


def state_csv(state: str, message: str) -> str:
    """The CSV of a view without rows: its state and its message."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(("state", "message"))
    writer.writerow((state, message))
    return buffer.getvalue()
