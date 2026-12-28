"""The names of Nextflow tasks, as its trace and its error messages give them.

A name is ``WORKFLOW:SUBWORKFLOW:PROCESS (tag)``, or without the tag. The tag
is the process's own text and can hold colons and parentheses: nanometanf's
per-organism processes are tagged ``barcode01:taxid263``. The name is
therefore cut at the first " (" before the workflow path is taken off.
"""

from typing import Tuple


def _parts(name: str) -> Tuple[str, str]:
    """(the process without its workflow path, " (tag)" or "")."""
    path, opening, tag = name.strip().partition(" (")
    return path.rsplit(":", 1)[-1].strip(), opening + tag


def process_name(name: str) -> str:
    """``PROCESS`` of a task's full name or of its label."""
    return _parts(name)[0]


def task_label(name: str) -> str:
    """``PROCESS (tag)``: a task's full name without its workflow path."""
    return "".join(_parts(name))
