"""The Preparation page's words (plan 4e, Task 7; design decisions 2, 6, 9
and 13).

Every sentence the page states about the data is decided here, once, for
Dash and for the ``/v2`` page: the level of each stage's last record, what
is on disk for a stage, what Delete All deletes (F6) and why a delete is
refused during an analysis (D13). No sentence names a server path: the
Preparation view is readable from another computer.

Plain functions and constants; no pydantic (the Dash app imports this
module).
"""

from __future__ import annotations

from typing import Any, List, Mapping, Optional, Sequence

#: Genome list page size (design decision 6).
PAGE_SIZE = 25
#: Which genome list a page shows: the switched-on organisms whose genome is
#: missing, or those whose genome is present.
SHOW_CHOICES = ("missing", "present")

#: The view's error message; ``kind`` is the exception's type only.
READ_FAILED = "The preparation state could not be read ({kind})."

#: A stage with no record yet.
NOT_RUN = "Not run"
#: The label of a record's level.
LEVEL_LABELS = {
    "done": "Done",
    "warnings": "Completed with warnings",
    "failed": "Failed",
    "skipped": "Skipped",
    "cancelled": "Cancelled",
}

# -- what is on disk for each stage -------------------------------------

NO_DATABASE = "No Kraken2 database is configured."
DATABASE_COMPLETE = "The configured Kraken2 database holds every required file."
DATABASE_MISSING = "The configured Kraken2 database folder was not found."
INDEX_PRESENT = "A taxonomy index of this database is on disk."
INDEX_ABSENT = "No taxonomy index of this database is on disk."
MAPPINGS_ABSENT = "No taxid mappings of this database are on disk."
MAPPINGS_PRESENT = "Taxid mappings of this database are on disk."
TAXONOMY_PRESENT = "A taxonomy cache snapshot is on disk."
TAXONOMY_ABSENT = "No taxonomy cache snapshot is on disk."
READINESS_FACT = "The readiness checklist states the current result."
NO_ORGANISM_SWITCHED_ON = "No watchlist organism is switched on."
#: The genome lists when empty (Dash's words, ``update_genome_stats``).
ALL_GENOMES_PRESENT = "All genomes downloaded."
NO_GENOME_PRESENT = "No genomes downloaded yet."

# -- the database section (Dash's words) --------------------------------

NO_DATABASE_SCANNED = "No database scanned"
NOT_IN_DATABASE_LABEL = "Not in this database"
GENUS_ONLY_LABEL = "Genus-level only"
SHARED_NODES_LABEL = "Shared database nodes (reported as 'X or Y')"
#: Names shown per coverage line before "and N more" (Dash shows six).
COVERAGE_NAMES_SHOWN = 6
#: Shared nodes shown (Dash shows three).
SHARED_NODES_SHOWN = 3

# -- tools (Dash's System Requirements words) ---------------------------

TOOLS = (
    ("datasets", "NCBI datasets CLI", "downloading reference genomes"),
    ("makeblastdb", "BLAST+ toolkit", "building BLAST databases"),
    ("kraken2-inspect", "kraken2-inspect", "building the taxonomy index"),
)

# -- deleting genomes (F6, D13) ------------------------------------------

DELETE_DURING_RUN = (
    "Genomes cannot be deleted while an analysis is running: the pipeline "
    "reads the reference genomes and BLAST databases from this cache. Stop "
    "the run or wait for it to finish.")
DELETE_DURING_START = (
    "Genomes cannot be deleted while an analysis is starting: the pipeline "
    "reads the reference genomes and BLAST databases from this cache. Wait "
    "for the start to finish and stop the run first.")
DELETE_DURING_ON_DEMAND = (
    "Genomes cannot be deleted while an on-demand validation is running: it "
    "reads the reference genomes and BLAST databases from this cache. Wait "
    "for it to finish.")
DELETE_REFUSED_TITLE = "Delete refused"


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def level_label(level: Optional[str]) -> str:
    """The label of a record's level; ``NOT_RUN`` without a record."""
    if level is None:
        return NOT_RUN
    return LEVEL_LABELS.get(level, level)


def database_incomplete(missing: Sequence[str]) -> str:
    return ("The configured Kraken2 database is incomplete; missing: "
            + ", ".join(missing) + ".")


def mappings_present(entries: int) -> str:
    return (f"Taxid mappings of this database are on disk for "
            f"{_plural(entries, 'watchlist entry', 'watchlist entries')}.")


def genomes_fact(present: int, wanted: int) -> str:
    if not wanted:
        return NO_ORGANISM_SWITCHED_ON
    verb = "is" if present == 1 else "are"
    return (f"{present} of {_plural(wanted, 'reference genome', 'reference genomes')}"
            f" of the switched-on watchlist {verb} present.")


def blast_fact(with_blast: int, present: int) -> str:
    if not present:
        return ("No reference genome of the switched-on watchlist is present, "
                "so there is no BLAST database to build.")
    verb = "has" if with_blast == 1 else "have"
    return (f"{with_blast} of {_plural(present, 'present reference genome', 'present reference genomes')}"
            f" {verb} a BLAST database.")


def tools_fact(found: int, total: int) -> str:
    return f"{found} of {total} tools that preparation runs here were found."


def mapping_count_text(mapped: int, total: int, unmapped: int) -> str:
    """Dash's mapping count (``update_taxmap_status_info``)."""
    if not total:
        return "0 species mapped"
    if unmapped > 0:
        return f"{mapped}/{total} mapped ({unmapped} not in database)"
    return f"{mapped} species mapped"


def database_type_text(label: Optional[str], overridden: bool,
                       detected_by: str) -> str:
    """Dash's database taxonomy line."""
    if not label:
        return NO_DATABASE_SCANNED
    text = f"Database taxonomy: {label}"
    if overridden:
        text += " (operator override)"
    elif detected_by:
        text += f" -- {detected_by}"
    return text


def _shown(names: Sequence[str]) -> str:
    text = ", ".join(str(n) for n in names[:COVERAGE_NAMES_SHOWN])
    if len(names) > COVERAGE_NAMES_SHOWN:
        text += f", and {len(names) - COVERAGE_NAMES_SHOWN} more"
    return text


def coverage_lines(absent: Sequence[str], genus_only: Sequence[str],
                   ambiguous: Mapping[str, Sequence[str]]) -> List[str]:
    """Dash's coverage warnings: what the database cannot express, so an
    ALL CLEAR is read correctly (an absent entry yields no result, not a
    negative one)."""
    lines = []
    if absent:
        lines.append(f"{NOT_IN_DATABASE_LABEL}: {_shown(list(absent))}")
    if genus_only:
        lines.append(f"{GENUS_ONLY_LABEL}: {_shown(list(genus_only))}")
    if ambiguous:
        pairs = [f"{node}: {', '.join(str(x) for x in names)}"
                 for node, names in list(ambiguous.items())[:SHARED_NODES_SHOWN]]
        lines.append(f"{SHARED_NODES_LABEL}: " + "; ".join(pairs))
    return lines


def delete_all_sentence(count: int, outside: int) -> str:
    """What Delete All deletes (F6): every genome in the cache, with the
    number that belong to no switched-on watchlist organism named."""
    if count <= 0:
        return "The genome cache holds no genome; nothing will be deleted."
    if count == 1:
        sentence = ("1 genome in the cache will be deleted with its BLAST "
                    "database")
        if outside:
            sentence += "; it belongs to no switched-on watchlist organism"
        return sentence + "."
    sentence = (f"{count} genomes in the cache will be deleted with their "
                "BLAST databases")
    if outside:
        sentence += (f"; {outside} of them "
                     f"{'belongs' if outside == 1 else 'belong'} to no "
                     "switched-on watchlist organism")
    return sentence + "."


def _on_demand_running() -> bool:
    """Whether an on-demand validation job of this process is running.

    Dash runs it as a background job; the app's job manager records each
    job it started by name (``background_manager``). False when it cannot
    say (the manager module is not importable here)."""
    try:
        from nanometa_live.app.utils.background_manager import (
            on_demand_validation_running)
    except ImportError:  # pragma: no cover - Dash is always installed
        return False
    return on_demand_validation_running()


def analysis_starting(status: Optional[Mapping[str, Any]]) -> bool:
    """Whether the backend status says an analysis is starting."""
    st = status or {}
    return bool(st.get("starting") or st.get("pipeline_status") == "starting")


def analysis_active(status: Optional[Mapping[str, Any]]) -> bool:
    """Whether the backend status says an analysis is starting or running
    (the one definition the import refusal, the export note and the delete
    refusal share)."""
    return analysis_starting(status) or bool((status or {}).get("running"))


def activity_refusal(status: Optional[Mapping[str, Any]],
                     sentences: Mapping[str, str]) -> Optional[str]:
    """Why an action that changes the reference data may not run now, or
    None: the sentence of ``sentences`` for what runs (``starting``,
    ``running`` or ``on_demand``).

    Read from the backend status (an analysis starting or running) and from
    this process's on-demand validation job. Shared by the delete refusal
    (D13) and the import refusal (plan 4f, decision 14)."""
    st = status or {}
    if analysis_starting(st):
        return sentences["starting"]
    if analysis_active(st):
        return sentences["running"]
    if _on_demand_running():
        return sentences["on_demand"]
    return None


def delete_refusal(status: Optional[Mapping[str, Any]]) -> Optional[str]:
    """Why a genome may not be deleted now, or None (D13).

    Refused while the backend status says an analysis is running or
    starting, or while an on-demand validation runs: both read genomes and
    BLAST databases from the cache, and a delete would break them partway.
    """
    return activity_refusal(status, {"starting": DELETE_DURING_START,
                                     "running": DELETE_DURING_RUN,
                                     "on_demand": DELETE_DURING_ON_DEMAND})
