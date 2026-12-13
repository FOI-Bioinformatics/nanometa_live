"""The stages of preparation and the record each stage run leaves.

A stage run returns a ``StageRecord``: its level (done, warnings, failed,
skipped, cancelled), one sentence decided here, the details the sentence
summarises (organism names, missing tools) and its counts. Dash, the
``/v2`` page and ``nanometa-prepare`` show the same record, and the records
are kept in the project's state folder for both interfaces to read, also
from another computer, so no sentence or detail may name a server path.

Imported by Dash, so it imports no pydantic and nothing from ``api/``.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Mapping, Optional, Sequence, Tuple


class PrepStage(str, Enum):
    """Preparation stages in execution order."""
    VERIFY_DB = "verify_db"
    BUILD_INDEX = "build_index"
    GENERATE_MAPPINGS = "generate_mappings"
    DOWNLOAD_GENOMES = "download_genomes"
    BUILD_BLAST_DBS = "build_blast_dbs"
    CACHE_TAXONOMY = "cache_taxonomy"
    CHECK_TOOLS = "check_tools"
    READINESS_CHECK = "readiness_check"


STAGE_LABELS = {
    PrepStage.VERIFY_DB: "Verifying Kraken2 database",
    PrepStage.BUILD_INDEX: "Building taxonomy index",
    PrepStage.GENERATE_MAPPINGS: "Generating taxid mappings",
    PrepStage.DOWNLOAD_GENOMES: "Downloading reference genomes",
    PrepStage.BUILD_BLAST_DBS: "Building BLAST databases",
    PrepStage.CACHE_TAXONOMY: "Caching taxonomy data",
    PrepStage.CHECK_TOOLS: "Checking external tools",
    PrepStage.READINESS_CHECK: "Running readiness check",
}

# A failure of these stops Run All: nothing after them can work.
CRITICAL_STAGES: Tuple[PrepStage, ...] = (PrepStage.VERIFY_DB,
                                          PrepStage.BUILD_INDEX)

StageLevel = Literal["done", "warnings", "failed", "skipped", "cancelled"]
LEVELS: Tuple[str, ...] = ("done", "warnings", "failed", "skipped", "cancelled")

_STAGE_VALUES = frozenset(s.value for s in PrepStage)


@dataclass(frozen=True)
class StageRecord:
    """What one run of one stage did."""
    stage: str
    level: StageLevel
    sentence: str
    details: Tuple[str, ...]
    counts: Mapping[str, int]
    finished_at: str  # ISO 8601, UTC

    def to_dict(self) -> dict:
        return {
            "stage": self.stage,
            "level": self.level,
            "sentence": self.sentence,
            "details": list(self.details),
            "counts": dict(self.counts),
            "finished_at": self.finished_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "StageRecord":
        """Read a record back; ValueError for anything not a record."""
        if not isinstance(data, Mapping):
            raise ValueError("a stage record is a mapping")
        stage = data.get("stage")
        level = data.get("level")
        if not isinstance(stage, str) or not isinstance(level, str):
            raise ValueError("stage and level are text")
        if stage not in _STAGE_VALUES:
            raise ValueError(f"unknown stage {stage!r}")
        if level not in LEVELS:
            raise ValueError(f"unknown level {level!r}")
        sentence = data.get("sentence")
        finished_at = data.get("finished_at")
        details = data.get("details", ())
        counts = data.get("counts", {})
        if not isinstance(sentence, str) or not isinstance(finished_at, str):
            raise ValueError("sentence and finished_at are text")
        if not isinstance(details, (list, tuple)) or not all(
                isinstance(d, str) for d in details):
            raise ValueError("details are a list of text")
        if not isinstance(counts, Mapping) or not all(
                isinstance(k, str) and isinstance(v, int)
                and not isinstance(v, bool) for k, v in counts.items()):
            raise ValueError("counts map text to whole numbers")
        return cls(stage, level, sentence, tuple(details), dict(counts),
                   finished_at)


def make_record(stage: PrepStage, level: str, sentence: str,
                details: Sequence[str] = (),
                counts: Optional[Mapping[str, int]] = None) -> StageRecord:
    """A record of ``stage`` finished now; ValueError for an unknown level."""
    if level not in LEVELS:
        raise ValueError(f"unknown level {level!r}")
    return StageRecord(
        stage=PrepStage(stage).value,
        level=level,  # type: ignore[arg-type]
        sentence=sentence,
        details=tuple(details),
        counts=dict(counts or {}),
        finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


class StageFailure(ValueError):
    """A stage that cannot do its work, with a sentence that names no path.

    The message (``str(exc)``) may carry the path for the log and for Dash's
    direct callers; the record shows ``sentence``.
    """

    def __init__(self, message: str, sentence: str):
        super().__init__(message)
        self.sentence = sentence


def run_succeeded(ran: Sequence[StageRecord]) -> bool:
    """Whether a run of the stages succeeded: no critical stage failed and
    nothing was cancelled (a non-critical failure is a warning of the run)."""
    critical = {s.value for s in CRITICAL_STAGES}
    return not any(
        r.level == "cancelled" or (r.level == "failed" and r.stage in critical)
        for r in ran)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


# -- outcomes shared by every stage ---------------------------------------


def failed(stage: PrepStage, reason: str) -> StageRecord:
    return make_record(stage, "failed",
                       f"{STAGE_LABELS[PrepStage(stage)]} failed: {reason}")


def failed_by_exception(stage: PrepStage, exc: BaseException) -> StageRecord:
    """An unexpected failure: the exception's type only (its text may hold a
    path); the full text is in the log."""
    return failed(stage, f"{type(exc).__name__} (see the log).")


def cancelled_before_start(stage: PrepStage) -> StageRecord:
    return make_record(stage, "cancelled", "Cancelled before it started.")


def done_without_detail(stage: PrepStage) -> StageRecord:
    return make_record(stage, "done",
                       f"{STAGE_LABELS[PrepStage(stage)]}: done.")


# -- verify_db ------------------------------------------------------------


NO_DATABASE_SENTENCE = "No Kraken2 database is configured."


def database_incomplete_sentence(missing: Sequence[str]) -> str:
    if missing:
        return ("The configured Kraken2 database is incomplete; missing: "
                + ", ".join(missing) + ".")
    return "The configured Kraken2 database could not be read."


def database_verified() -> StageRecord:
    return make_record(PrepStage.VERIFY_DB, "done",
                       "The Kraken2 database holds every required file.")


# -- build_index ----------------------------------------------------------


def index_built() -> StageRecord:
    return make_record(PrepStage.BUILD_INDEX, "done",
                       "The taxonomy index was built from the database.")


INDEX_NOT_BUILT_SENTENCE = (
    "The Kraken2 database could not be loaded; check that it is complete "
    "and that kraken2-inspect is installed.")


def index_skipped() -> StageRecord:
    return make_record(PrepStage.BUILD_INDEX, "skipped",
                       "The taxonomy index exists; it was not built again.")


# -- generate_mappings ----------------------------------------------------


def mappings_generated(entries: int) -> StageRecord:
    return make_record(
        PrepStage.GENERATE_MAPPINGS, "done",
        f"Taxid mappings were generated for "
        f"{_plural(entries, 'watchlist entry', 'watchlist entries')}.",
        counts={"entries": entries})


def mappings_skipped() -> StageRecord:
    return make_record(PrepStage.GENERATE_MAPPINGS, "skipped",
                       "Taxid mappings exist; they were not generated again.")


def mappings_without_entries() -> StageRecord:
    return make_record(PrepStage.GENERATE_MAPPINGS, "warnings",
                       "No watchlist entries found for mapping.",
                       counts={"entries": 0})


# -- download_genomes -----------------------------------------------------


# The cause is not known here: NCBI and GTDB may hold no single reference
# genome for the organism (a family, a genus, a toxin-producing algal
# group), or may not have been reached. The sentence used to say "usually
# NCBI/GTDB being unreachable" and "minimap2 is unaffected"; on the Phase 5
# rehearsal every miss was a taxon with no reference genome, and both
# confirmation methods need the genome.
GENOMES_FAILED_SENTENCE = (
    "{failed} reference genome(s) could not be downloaded: NCBI and GTDB "
    "may hold no reference genome for these organisms, or could not be "
    "reached. Their detections cannot be confirmed by sequence matching or "
    "genome alignment; classification is unaffected. If the cause was the "
    "network, run Prepare again once connected."
)


def genomes_none_switched_on() -> StageRecord:
    return make_record(
        PrepStage.DOWNLOAD_GENOMES, "done",
        "No switched-on watchlist organism, so no genome was fetched.",
        counts={"fetched": 0, "failed": 0, "present": 0})


def genomes_fetched(fetched: int, present: int) -> StageRecord:
    if fetched:
        sentence = (f"{_plural(fetched, 'reference genome was', 'reference genomes were')}"
                    f" fetched; {present} already present.")
    else:
        sentence = (f"All {_plural(present, 'reference genome', 'reference genomes')}"
                    " of the switched-on watchlist are present.")
    return make_record(PrepStage.DOWNLOAD_GENOMES, "done", sentence,
                       counts={"fetched": fetched, "failed": 0,
                               "present": present})


def genomes_with_failures(fetched: int, present: int,
                          failed_names: Sequence[str]) -> StageRecord:
    return make_record(
        PrepStage.DOWNLOAD_GENOMES, "warnings",
        GENOMES_FAILED_SENTENCE.format(failed=len(failed_names)),
        details=failed_names,
        counts={"fetched": fetched, "failed": len(failed_names),
                "present": present})


def genomes_cancelled(fetched: int, present: int,
                      failed_names: Sequence[str],
                      not_attempted: int) -> StageRecord:
    return make_record(
        PrepStage.DOWNLOAD_GENOMES, "cancelled",
        f"Cancelled: {_plural(fetched, 'reference genome was', 'reference genomes were')}"
        f" fetched before the cancel; {not_attempted} not attempted.",
        details=failed_names,
        counts={"fetched": fetched, "failed": len(failed_names),
                "present": present, "not_attempted": not_attempted})


def genomes_offline(present: int, missing_names: Sequence[str]) -> StageRecord:
    counts = {"fetched": 0, "failed": 0, "present": present,
              "missing": len(missing_names)}
    if not missing_names:
        return make_record(
            PrepStage.DOWNLOAD_GENOMES, "done",
            "Offline mode: every reference genome of the switched-on "
            "watchlist is present.", counts=counts)
    return make_record(
        PrepStage.DOWNLOAD_GENOMES, "warnings",
        f"Offline mode: skipped genome download; {len(missing_names)} "
        "watchlist genome(s) not present in the bundle. A bundle must carry "
        "them before these organisms can be confirmed.",
        details=missing_names, counts=counts)


# -- build_blast_dbs ------------------------------------------------------


def _named(names: Sequence[str], shown: int = 5) -> str:
    """Up to ``shown`` names, then how many more."""
    text = ", ".join(names[:shown])
    if len(names) > shown:
        text += f" and {len(names) - shown} more"
    return text


def blast_record(built: int, present: int, failures: Sequence[str],
                 not_attempted: int = 0,
                 failed_species: Sequence[str] = ()) -> StageRecord:
    counts = {"built": built, "present": present, "failed": len(failures)}
    if not_attempted:
        counts["not_attempted"] = not_attempted
        return make_record(
            PrepStage.BUILD_BLAST_DBS, "cancelled",
            f"Cancelled: {_plural(built, 'BLAST database was', 'BLAST databases were')}"
            f" built before the cancel; {not_attempted} not attempted.",
            details=failures, counts=counts)
    if failures:
        return make_record(
            PrepStage.BUILD_BLAST_DBS, "warnings",
            f"{len(failures)} BLAST database(s) failed to build"
            + (f": {_named(failed_species)}." if failed_species else "."),
            details=failures, counts=counts)
    return make_record(
        PrepStage.BUILD_BLAST_DBS, "done",
        f"{_plural(built, 'BLAST database was', 'BLAST databases were')} "
        f"built; {present} already present.", counts=counts)


def blast_failure_detail(species: str, reason: str) -> str:
    """One failed build, its reason kept only when it names no path."""
    if not reason or "/" in reason or "\\" in reason:
        reason = "makeblastdb failed; see the log"
    return f"{species} ({reason})"


# -- cache_taxonomy -------------------------------------------------------


def taxonomy_cached(count: int) -> StageRecord:
    return make_record(
        PrepStage.CACHE_TAXONOMY, "done",
        f"{_plural(count, 'taxonomy name was', 'taxonomy names were')} "
        "cached for offline use.", counts={"names": count})


def taxonomy_skipped() -> StageRecord:
    return make_record(
        PrepStage.CACHE_TAXONOMY, "skipped",
        "The taxonomy cache snapshot exists; it was not exported again.")


def taxonomy_failed(exc: BaseException) -> StageRecord:
    return make_record(
        PrepStage.CACHE_TAXONOMY, "warnings",
        f"Taxonomy cache export failed ({type(exc).__name__}); names are "
        "resolved online until it is exported.")


# -- check_tools ----------------------------------------------------------


def tools_record(missing: Sequence[str]) -> StageRecord:
    if not missing:
        return make_record(PrepStage.CHECK_TOOLS, "done",
                           "Every external tool was found.")
    return make_record(
        PrepStage.CHECK_TOOLS, "warnings",
        f"{_plural(len(missing), 'external tool was', 'external tools were')}"
        " not found.", details=missing, counts={"missing": len(missing)})


# -- readiness_check ------------------------------------------------------


def readiness_failure_detail(name: str, reason: str) -> str:
    """One critical readiness row: its reason is kept only when it names no
    path (a record is readable from another computer)."""
    reason = (reason or "").strip()
    if not reason or "/" in reason or "\\" in reason:
        return f"Readiness: {name}"
    return f"Readiness: {name} ({reason})"


def readiness_record(failures: Sequence[str]) -> StageRecord:
    if not failures:
        return make_record(PrepStage.READINESS_CHECK, "done",
                           "The readiness check found no critical problem.")
    return make_record(
        PrepStage.READINESS_CHECK, "warnings",
        f"The readiness check found "
        f"{_plural(len(failures), 'critical problem', 'critical problems')}.",
        details=failures, counts={"critical": len(failures)})
