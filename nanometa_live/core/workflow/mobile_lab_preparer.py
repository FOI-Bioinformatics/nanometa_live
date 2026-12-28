"""
Mobile lab preparation orchestrator for Nanometa Live.

Runs all steps needed to prepare for offline field operation:
database verification, index building, taxid mapping, genome downloads,
BLAST database construction, and taxonomy cache population.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from nanometa_live.core.workflow import preparation_records as records
from nanometa_live.core.workflow.preparation_records import (
    STAGE_LABELS,
    PrepStage,
    StageFailure,
    StageRecord,
)

logger = logging.getLogger(__name__)

_STAGES = list(PrepStage)
# A failure of these stops Run All: nothing after them can work.
_CRITICAL_STAGES = records.CRITICAL_STAGES
# Genomes fetched at once (design decision D4).
GENOME_FETCH_WORKERS = 3


def _never() -> bool:
    return False


def genome_taxid_for_entry(entry: Mapping[str, Any]) -> Optional[int]:
    """Taxid a watchlist entry's reference genome is cached under, or None.

    The database taxid when the entry carries one (every bacterial Bioshield
    agent: its own ``taxid`` is a synthetic pseudo-taxid), else the entry
    taxid. Counting, fetching, the one-row download and deleting all name a
    genome by this rule (F4); looking genomes up by the entry taxid alone
    made 8 prepared references invisible and reported "0 downloaded / 129
    missing" on a Bioshield deployment (2026-08-19).
    """
    from nanometa_live.core.utils.genome_manager import genome_cache_taxid
    return genome_cache_taxid(entry) or None


def _switched_on(entry: Mapping[str, Any]) -> bool:
    """An entry without an ``enabled`` flag counts as switched on."""
    return entry.get("enabled") is not False


@dataclass
class PrepProgress:
    """Progress state for the preparation process."""
    stage: PrepStage
    stage_label: str = ""
    stage_index: int = 0
    total_stages: int = len(PrepStage)
    stage_detail: str = ""
    stage_progress: float = 0.0  # 0-100 within current stage
    overall_progress: float = 0.0  # 0-100 across all stages

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stage": self.stage.value,
            "stage_label": self.stage_label,
            "stage_index": self.stage_index,
            "total_stages": self.total_stages,
            "stage_detail": self.stage_detail,
            "stage_progress": self.stage_progress,
            "overall_progress": self.overall_progress,
        }


@dataclass
class PreparationResult:
    """Result of the preparation process."""
    success: bool
    stages_completed: List[str] = field(default_factory=list)
    stages_failed: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    genomes_downloaded: int = 0
    # Genomes that were attempted but failed to download (no reference genome
    # at NCBI/GTDB, or the services not reached). Explains a low genome/BLAST-DB
    # count to the operator.
    genomes_failed: int = 0
    blast_dbs_built: int = 0
    # Honest breakdown so "N genomes, M BLAST DBs" is explainable: DBs already
    # present from a prior run (correctly skipped) and DBs that failed to build.
    blast_dbs_present: int = 0
    blast_dbs_failed: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "stages_completed": self.stages_completed,
            "stages_failed": self.stages_failed,
            "errors": self.errors,
            "warnings": self.warnings,
            "genomes_downloaded": self.genomes_downloaded,
            "genomes_failed": self.genomes_failed,
            "blast_dbs_built": self.blast_dbs_built,
            "blast_dbs_present": self.blast_dbs_present,
            "blast_dbs_failed": self.blast_dbs_failed,
        }


def _fold(result: PreparationResult, record: StageRecord) -> StageRecord:
    """Carry a record's warnings and counts into the command line's summary.

    Used per stage (Dash's direct callers read the summary they pass in) and
    by ``prepare()`` for the whole run (planning ruling P1). Returns the
    record.
    """
    if record.level == "warnings":
        result.warnings.append(record.sentence)
    if record.level in ("warnings", "cancelled"):
        result.warnings.extend(record.details)
    counts = record.counts
    if record.stage == PrepStage.DOWNLOAD_GENOMES.value:
        result.genomes_downloaded = counts.get("fetched", 0)
        result.genomes_failed = counts.get("failed", 0)
    elif record.stage == PrepStage.BUILD_BLAST_DBS.value:
        result.blast_dbs_built = counts.get("built", 0)
        result.blast_dbs_present = counts.get("present", 0)
        result.blast_dbs_failed = [{"detail": d} for d in record.details]
    return record


# Type alias for progress callback
ProgressCallback = Callable[[PrepProgress], None]


class MobileLabPreparer:
    """
    Orchestrates all preparation steps for offline field operation.

    One public entry point per stage (``run_stage``) and one for the whole
    sequence (``run_all``); each stage run returns a ``StageRecord`` whose
    level and sentence say what happened. ``prepare()`` is the command
    line's summary of ``run_all``.
    """

    def __init__(
        self,
        config: Dict[str, Any],
        nanometa_home: Optional[str] = None,
        progress_callback: Optional[ProgressCallback] = None,
        watchlist_entries: Optional[List[Dict[str, Any]]] = None,
    ):
        if nanometa_home is None:
            # Honor config["data_dir"] (seeded by the CLI entry
            # point from --data-dir); ``~/.nanometa`` is only the
            # last-resort default when neither is supplied.
            from nanometa_live.core.utils.paths import NanometaPaths
            nanometa_home = str(NanometaPaths.from_config(config).data_dir)
        self.config = config
        self.home = Path(nanometa_home)
        self.home.mkdir(parents=True, exist_ok=True)
        self._progress_cb = progress_callback or (lambda p: None)
        self._cancelled = False
        # The caller's cancel question for the stage being run.
        self._cancel_check: Callable[[], bool] = _never
        # Watchlist entries injected from the main process via the
        # ``watchlist-entries-snapshot`` store. Required when a stage runs
        # in a DiskcacheManager background worker, where the WatchlistManager
        # singleton is empty. Each entry: {name, taxid, db_taxid, enabled, ...}.
        self._injected_entries = watchlist_entries

    def cancel(self):
        """Signal cancellation."""
        self._cancelled = True

    def _is_cancelled(self) -> bool:
        return self._cancelled or bool(self._cancel_check())

    def _report(self, stage: PrepStage, index: int, detail: str = "",
                stage_pct: float = 0.0):
        total = len(PrepStage)
        overall = ((index + stage_pct / 100.0) / total) * 100.0
        progress = PrepProgress(
            stage=stage,
            stage_label=STAGE_LABELS.get(stage, stage.value),
            stage_index=index,
            total_stages=total,
            stage_detail=detail,
            stage_progress=stage_pct,
            overall_progress=min(overall, 100.0),
        )
        self._progress_cb(progress)

    # -- Public entry points --

    def run_stage(
        self,
        stage: PrepStage,
        *,
        skip_existing: bool = False,
        cancelled: Callable[[], bool] = _never,
    ) -> StageRecord:
        """Run one stage and return its record; never raises for its work.

        Run alone (``skip_existing`` False), every stage redoes its work,
        except that the genome stage never fetches a present genome and the
        BLAST stage never rebuilds a complete database (D1). ``cancelled`` is
        asked between items (genomes, BLAST builds).
        """
        stage = PrepStage(stage)
        idx = _STAGES.index(stage)
        self._cancel_check = cancelled
        try:
            if self._is_cancelled():
                return records.cancelled_before_start(stage)
            self._report(stage, idx, "Starting...")
            try:
                method = getattr(self, f"_run_{stage.value}")
                record = method(idx, PreparationResult(success=True),
                                skip_existing)
            except StageFailure as exc:
                logger.warning("Stage %s failed: %s", stage.value, exc)
                record = records.failed(stage, exc.sentence)
            except Exception as exc:
                # Top-level stage dispatcher: each _run_<stage> method runs a
                # different mix of subprocess / network / file I/O work, so
                # any failure becomes the stage's record (its type only; the
                # text, which may hold a path, is logged).
                logger.exception("Stage %s failed: %s", stage.value, exc)
                record = records.failed_by_exception(stage, exc)
            if record is None:
                record = records.done_without_detail(stage)
            self._report(stage, idx, "Complete", 100.0)
            return record
        finally:
            self._cancel_check = _never

    def run_all(
        self,
        *,
        skip_existing: bool = True,
        cancelled: Callable[[], bool] = _never,
        on_record: Callable[[StageRecord], None] = lambda r: None,
    ) -> List[StageRecord]:
        """Run the stages in order; return the records of those that ran.

        With ``skip_existing`` the index, the mappings and the taxonomy cache
        are skipped when their output exists. A failed database check or
        index stops the run; so does a cancel, which is asked between stages
        (a stage not started leaves no record).
        """
        done: List[StageRecord] = []
        for stage in _STAGES:
            if self._cancelled or cancelled():
                break
            record = self.run_stage(stage, skip_existing=skip_existing,
                                    cancelled=cancelled)
            done.append(record)
            on_record(record)
            if record.level == "cancelled":
                break
            if record.level == "failed" and stage in _CRITICAL_STAGES:
                break
        return done

    def prepare(
        self,
        skip_existing: bool = True,
    ) -> PreparationResult:
        """Run all preparation steps; the command line's summary (P1)."""
        result = PreparationResult(success=True)
        ran = self.run_all(skip_existing=skip_existing)
        for record in ran:
            stage = PrepStage(record.stage)
            if record.level == "failed":
                result.stages_failed.append(record.stage)
                result.errors.append(record.sentence)
                if stage in _CRITICAL_STAGES:
                    result.success = False
            elif record.level == "cancelled":
                result.errors.append(record.sentence)
            else:
                result.stages_completed.append(record.stage)
            _fold(result, record)
        if self._cancelled and len(ran) < len(_STAGES):
            result.success = False
            result.errors.append("Preparation cancelled by user")
        return result

    # -- Stage bodies (Dash calls some directly until plan 4e Task 6) --

    def _run_verify_db(self, idx: int, result: PreparationResult,
                       skip_existing: bool) -> StageRecord:
        from nanometa_live.core.utils.kraken_utils import (
            check_kraken_db, verify_kraken_db,
        )
        db_path = self.config.get("kraken_db", "")
        if not db_path:
            raise StageFailure("No kraken_db configured",
                               records.NO_DATABASE_SENTENCE)
        self._report(PrepStage.VERIFY_DB, idx, "Checking the database", 50.0)
        if not verify_kraken_db(db_path):
            _, missing = check_kraken_db(db_path)
            raise StageFailure(
                f"Invalid Kraken2 database at {db_path}",
                records.database_incomplete_sentence(missing))
        # Ensure inspect file exists
        self._ensure_inspect_file(db_path)
        return _fold(result, records.database_verified())

    def _ensure_inspect_file(self, db_path: str):
        """Generate inspect.txt if missing."""
        inspect_path = Path(db_path) / "inspect.txt"
        if inspect_path.exists():
            return
        from nanometa_live.core.utils.kraken_utils import inspect_kraken_db
        import shutil
        if shutil.which("kraken2-inspect"):
            logger.info("Generating inspect.txt for Kraken2 database")
            success, msg = inspect_kraken_db(db_path, str(inspect_path))
            if not success:
                logger.warning(f"Could not generate inspect.txt: {msg}")

    def _run_build_index(self, idx: int, result: PreparationResult,
                         skip_existing: bool) -> StageRecord:
        from nanometa_live.core.taxonomy.taxid_mapping import (
            TaxidMapper, get_database_hash
        )
        db_path = self.config.get("kraken_db", "")
        db_hash = get_database_hash(db_path)
        # TaxidMapper writes ``{db_hash}_index.json`` (and deletes a legacy
        # pickle), so the pickle probe never found an index and skip_existing
        # rebuilt on every preparation (audit 2026-11-06, finding 37).
        # The folder TaxidMapper writes (the project's when a project is
        # set), not ``<home>/mappings``, which nothing writes since projects.
        from nanometa_live.core.utils.paths import get_mappings_dir_from_env
        index_file = Path(get_mappings_dir_from_env()) / f"{db_hash}_index.json"

        if skip_existing and index_file.exists():
            self._report(PrepStage.BUILD_INDEX, idx, "Index already exists", 100.0)
            return _fold(result, records.index_skipped())

        self._report(PrepStage.BUILD_INDEX, idx, "Loading database taxonomy", 30.0)
        mapper = TaxidMapper()
        # load_database answers False when no index can be built (no
        # inspect.txt and no kraken2-inspect); that is not a built index.
        if mapper.load_database(db_path) is False:
            raise StageFailure(f"Could not load the database at {db_path}",
                               records.INDEX_NOT_BUILT_SENTENCE)
        self._report(PrepStage.BUILD_INDEX, idx, "Index built", 100.0)
        return _fold(result, records.index_built())

    def _run_generate_mappings(self, idx: int, result: PreparationResult,
                               skip_existing: bool) -> StageRecord:
        from nanometa_live.core.taxonomy.taxid_mapping import (
            TaxidMapper, get_mapping_cache_path
        )
        db_path = self.config.get("kraken_db", "")
        cache_path = get_mapping_cache_path(db_path)

        if skip_existing and cache_path.exists():
            self._report(PrepStage.GENERATE_MAPPINGS, idx,
                         "Mappings already exist", 100.0)
            return _fold(result, records.mappings_skipped())

        # Every entry, switched on or off (F5): an organism switched on
        # later must already have its mapping, because on a GTDB or flextaxd
        # database the grafted select agents are found through it.
        entries = self._get_watchlist_entries()
        if not entries:
            self._report(PrepStage.GENERATE_MAPPINGS, idx,
                         "No watchlist entries to map", 100.0)
            return _fold(result, records.mappings_without_entries())

        self._report(PrepStage.GENERATE_MAPPINGS, idx,
                     f"Mapping {len(entries)} entries", 30.0)
        mapper = TaxidMapper()
        mapper.load_database(db_path)
        mapper.generate_mappings(entries)
        return _fold(result, records.mappings_generated(len(entries)))

    def _genome_targets(self) -> List[Tuple[int, Dict[str, Any]]]:
        """(genome taxid, entry) of the switched-on watchlist, one per genome."""
        targets: List[Tuple[int, Dict[str, Any]]] = []
        seen = set()
        for entry in self._get_watchlist_entries():
            if not _switched_on(entry):
                continue
            taxid = genome_taxid_for_entry(entry)
            if not taxid or taxid in seen:
                continue
            seen.add(taxid)
            targets.append((taxid, entry))
        return targets

    def _genome_manager(self):
        from nanometa_live.core.utils.genome_manager import get_genome_manager
        # Pass offline_mode explicitly: a stage may run in a DiskcacheManager
        # worker where the genome-manager singleton starts fresh (offline_mode
        # defaults False), so without this an imported/offline system would
        # still reach out to NCBI.
        return get_genome_manager(
            self.config.get("genome_cache_dir") or str(self.home),
            offline_mode=bool(self.config.get("offline_mode", False)),
        )

    def _run_download_genomes(self, idx: int, result: PreparationResult,
                              skip_existing: bool) -> StageRecord:
        # skip_existing does not apply: a present genome is never fetched
        # again, whether the stage runs alone or in Run All (D1).
        manager = self._genome_manager()
        targets = self._genome_targets()
        if not targets:
            return _fold(result, records.genomes_none_switched_on())

        present, missing = [], []
        for taxid, entry in targets:
            (present if manager.has_genome(taxid) else missing).append(
                (taxid, entry))

        def name_of(taxid: int, entry: Mapping[str, Any]) -> str:
            return entry.get("name") or f"taxid {taxid}"

        if self.config.get("offline_mode", False):
            # Imported/offline system: rely on the genomes shipped in the
            # bundle; never download (D7).
            self._report(PrepStage.DOWNLOAD_GENOMES, idx,
                         "Offline mode: using bundled genomes", 100.0)
            return _fold(result, records.genomes_offline(
                len(present), [name_of(t, e) for t, e in missing]))
        if not missing:
            return _fold(result, records.genomes_fetched(0, len(present)))
        if self._is_cancelled():
            return _fold(result, records.genomes_cancelled(
                0, len(present), [], len(missing)))

        from nanometa_live.core.taxonomy.database_profile import (
            kingdom_hint_for_database,
        )
        total = len(missing)

        def progress(done: int, _total: int, name: str) -> None:
            self._report(PrepStage.DOWNLOAD_GENOMES, idx,
                         f"({done}/{total}) {name}", done / total * 100.0)

        got = manager.download_genomes_batch(
            [download_entry(entry) for _, entry in missing],
            max_workers=GENOME_FETCH_WORKERS,
            progress_callback=progress,
            kingdom_hint=kingdom_hint_for_database(self.config),
            cancelled=self._is_cancelled,
        )
        fetched, not_attempted, failed_names = 0, 0, []
        for taxid, entry in missing:
            if taxid not in got:
                not_attempted += 1
            elif got[taxid]:
                fetched += 1
            else:
                failed_names.append(name_of(taxid, entry))
        if not_attempted:
            record = records.genomes_cancelled(
                fetched, len(present), failed_names, not_attempted)
        elif failed_names:
            # A failed download is almost always the NCBI/GTDB endpoint being
            # unreachable (the circuit breaker then short-circuits the rest).
            record = records.genomes_with_failures(
                fetched, len(present), failed_names)
        else:
            record = records.genomes_fetched(fetched, len(present))
        return _fold(result, record)

    def _run_build_blast_dbs(self, idx: int, result: PreparationResult,
                             skip_existing: bool) -> StageRecord:
        # makeblastdb is local, but keep the manager offline-consistent so it
        # never lazily fetches anything on an imported/offline system.
        manager = self._genome_manager()
        taxids = [taxid for taxid, _ in self._genome_targets()]
        self._report(PrepStage.BUILD_BLAST_DBS, idx,
                     "Building missing BLAST databases", 30.0)
        # Only missing databases are built, and failed ones retried; a
        # complete database is never rebuilt (D1).
        report = manager.build_missing_blast_dbs_detailed(
            retry=True, taxids=taxids, cancelled=self._is_cancelled)
        species = [f.get("species") or f"taxid {f.get('taxid')}"
                   for f in report["failed"]]
        failures = [
            records.blast_failure_detail(name, f.get("reason", ""))
            for name, f in zip(species, report["failed"])
        ]
        return _fold(result, records.blast_record(
            report["built"], report["already_present"], failures,
            report.get("not_attempted", 0), failed_species=species))

    def _run_cache_taxonomy(self, idx: int, result: PreparationResult,
                            skip_existing: bool) -> StageRecord:
        snapshot_path = self.home / "cache" / "taxonomy_snapshot.json"
        if skip_existing and snapshot_path.exists():
            return _fold(result, records.taxonomy_skipped())
        self._report(PrepStage.CACHE_TAXONOMY, idx,
                     "Exporting taxonomy cache snapshot", 50.0)
        try:
            from nanometa_live.core.utils.offline_cache import OfflineTaxonomyCache
            cache = OfflineTaxonomyCache()
            count = int(cache.export_snapshot(str(snapshot_path)) or 0)
            logger.info(f"Exported {count} taxonomy cache entries")
        except (ImportError, AttributeError, FileNotFoundError, PermissionError, OSError, TypeError, ValueError) as e:
            logger.warning("Taxonomy cache export failed: %s", e)
            return _fold(result, records.taxonomy_failed(e))
        return _fold(result, records.taxonomy_cached(count))

    def _run_check_tools(self, idx: int, result: PreparationResult,
                         skip_existing: bool) -> StageRecord:
        import shutil
        # Tools that run locally (not inside pipeline containers).
        # kraken2 and fastp run inside Nextflow containers, not checked here.
        tools = {
            "nextflow": "pipeline orchestration",
            "kraken2-inspect": "building taxonomy index",
            "datasets": "downloading reference genomes from NCBI",
            "makeblastdb": "building BLAST databases",
        }
        # Only check blastn if validation is enabled
        blast_enabled = self.config.get("blast_validation", False)
        if isinstance(blast_enabled, str):
            blast_enabled = blast_enabled.lower() in ("true", "yes", "1")
        if blast_enabled:
            tools["blastn"] = "on-demand read validation"

        missing: List[str] = []
        # Check container runtime matching profile
        profile = self.config.get("pipeline_profile", "docker")
        if profile == "conda":
            tools["conda"] = f"pipeline execution (profile: {profile})"
        elif profile in ("singularity", "apptainer"):
            # Accept either
            if not (shutil.which("singularity") or shutil.which("apptainer")):
                missing.append(
                    f"Neither singularity nor apptainer found "
                    f"(required by pipeline_profile: {profile})"
                )
        else:
            tools["docker"] = f"pipeline execution (profile: {profile})"

        tool_list = list(tools.items())
        for i, (tool, purpose) in enumerate(tool_list):
            pct = (i / len(tool_list)) * 100.0
            self._report(PrepStage.CHECK_TOOLS, idx, f"Checking {tool}", pct)
            if not shutil.which(tool):
                missing.append(f"Tool not found: {tool} (needed for {purpose})")
        return _fold(result, records.tools_record(missing))

    def _run_readiness_check(self, idx: int, result: PreparationResult,
                             skip_existing: bool) -> StageRecord:
        from nanometa_live.core.workflow.readiness_checker import ReadinessChecker
        self._report(PrepStage.READINESS_CHECK, idx,
                     "Running final readiness check", 50.0)
        checker = ReadinessChecker()
        # The injected snapshot: in a background worker the watchlist
        # singleton is empty (CLAUDE.md, background callback isolation).
        report = checker.check_readiness(
            self.config, str(self.home),
            watchlist_entries=self._injected_entries)
        failures = []
        for fail in ([] if report.ready else report.critical_failures):
            detail = records.readiness_failure_detail(fail.name, fail.message)
            if fail.message and detail == f"Readiness: {fail.name}":
                # The reason names a path: the log keeps it, the record not.
                logger.warning("Readiness check %s failed: %s", fail.name,
                               fail.message)
            failures.append(detail)
        return _fold(result, records.readiness_record(failures))

    def _get_watchlist_entries(self) -> List[Dict[str, Any]]:
        """Return watchlist entries for mapping / genome download.

        Every entry, with its ``enabled`` flag and its own ``db_taxid``.
        Prefers entries injected from the main process (the
        ``watchlist-entries-snapshot`` store) so this works inside a
        background worker where the WatchlistManager singleton is empty;
        otherwise the same snapshot is read from the live watchlist.
        """
        try:
            from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection
            mc = get_mapping_collection()
            raw = self._injected_entries
            if not raw:
                from nanometa_live.core.watchlist.snapshot import (
                    watchlist_entries_snapshot,
                )
                raw = watchlist_entries_snapshot(self.config)
            result = []
            for e in raw:
                taxid = e.get("taxid")
                if not taxid:
                    continue
                db_taxid = e.get("db_taxid")
                # Operator db_taxid wins outright, mirroring
                # parameter_mapping.build_species_list -- prep and the
                # launch-time species list must agree on the node
                # (2026-08-17 reaudit, G2).
                kraken_taxid = db_taxid or (
                    mc.get_db_taxid(taxid) if mc else None
                )
                result.append({
                    "taxid": taxid,
                    "name": e.get("name", ""),
                    "db_taxid": db_taxid,
                    "kraken_taxid": kraken_taxid or taxid,
                    "names_alt": e.get("names_alt") or [],
                    "enabled": e.get("enabled", True),
                    "taxid_ncbi": e.get("taxid_ncbi"),
                    "gtdb_taxonomy": e.get("gtdb_taxonomy"),
                })
            return result
        except (ImportError, AttributeError, OSError, TypeError, ValueError) as exc:
            logger.warning("Watchlist entries could not be read: %s", exc)
            return []


def download_entry(entry: Mapping[str, Any]) -> Dict[str, Any]:
    """What the batch download needs: both taxids, the name, GTDB lineage."""
    return {
        "taxid": entry.get("taxid"),
        "db_taxid": entry.get("db_taxid"),
        "taxid_ncbi": entry.get("taxid_ncbi"),
        "name": entry.get("name", ""),
        "gtdb_taxonomy": entry.get("gtdb_taxonomy"),
    }
