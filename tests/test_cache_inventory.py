"""Every module-level cache must be covered by both reset paths.

The round-3 audit found five caches that survived `clear_all_loader_caches`
(run boundaries) and `instrument.reset_caches` (perf cold cells): the
taxonomy map, the PAF breadth cache, the validation-parser singletons, the
organisms memo and the pathogen memos. The failure mode recurs whenever a
new cache is added, so this test greps the loader stack for module-level
cache-shaped assignments and fails on any name not in the covered
inventory -- the structural fix the plan called a cache registry, done as
a fence instead of a refactor.
"""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

import nanometa_live

PKG = Path(nanometa_live.__file__).parent

# Modules whose module-level dict/OrderedDict/set assignments are treated
# as caches. Extend when a new module joins the per-poll loader stack.
WATCHED_MODULES = [
    "core/utils/loader_utils.py",
    "core/utils/classification_loaders.py",
    "core/utils/qc_loaders.py",
    "core/utils/seqkit_batch_cache.py",
    "core/utils/chopper_counts.py",
    "core/utils/report_accumulation.py",
    "core/utils/sample_detector.py",
    "core/utils/read_length_probe.py",
    "core/utils/staleness.py",
    "core/utils/taxpasta_loader.py",
    "core/parsers/paf_coverage_parser.py",
    "core/parsers/blast_validation_parser.py",
    "app/utils/organisms_memo.py",
    "app/utils/batch_progress.py",
    "app/utils/freshness.py",
    "app/tabs/kraken2_helpers.py",
    "app/tabs/validation_tab_helpers.py",
    "core/workflow/on_demand_helpers.py",
    # Not a loader module, but it held a cache of on-demand results until
    # 2026-11-28 and is where the next one would be added.
    "app/tabs/main_tab.py",
    "viewmodels/notices.py",
    "viewmodels/dashboard.py",
    "viewmodels/qc_table.py",
    "viewmodels/qc_charts.py",
    "viewmodels/qc_inputs.py",
    "viewmodels/taxonomy.py",
    "viewmodels/validation.py",
    "viewmodels/validation_reads.py",
    "viewmodels/validation_coverage_detail.py",
    "viewmodels/validation_consensus.py",
    "viewmodels/configuration.py",
    "viewmodels/deployment.py",
    "core/workflow/acknowledgements.py",
    "viewmodels/acknowledgements.py",
    # The /v2 exports' registry (plan 4c): its records live in an
    # ExportRegistry instance. Deliberately NOT cleared at a run boundary
    # (clear_all_loader_caches): an export's download lives as long as the
    # process (decision 10, ruling 6), it holds at most 20 small records,
    # and none describes a run's data. instrument.reset_caches empties it
    # (pinned in tests/test_api_exports.py). Listed so a module-level dict
    # added beside it is caught.
    "api/export_registry.py",
    # The watchlist service (plan 4d): the process's one owner of watchlist
    # changes, not a cache. Deliberately NOT cleared at a run boundary
    # (clear_all_loader_caches): dropping it between runs would leave the
    # process without the owner of the watchlist the next run screens with.
    # instrument.reset_caches and the test reset forget it
    # (reset_watchlist_service). It holds no module-level dict; listed so
    # one added beside it is caught. The modules it was split into (plan
    # 4d, Task 13b) likewise.
    "core/watchlist/service.py",
    "core/watchlist/service_outcomes.py",
    "core/watchlist/service_state.py",
    "core/watchlist/service_operations.py",
    "core/watchlist/entry_fields.py",
]

# Names covered by clear_all_loader_caches and/or instrument.reset_caches,
# or deliberately exempt (with the reason).
COVERED_OR_EXEMPT = {
    # broad_taxa._norm: an lru_cache of the matcher's pure, fixed name rule
    # (own-row lookup costs ~20% more without it); cleared by both reset
    # paths through clear_norm_cache, never stale.
    # cleared by clear_data_cache / clear_all_loader_caches
    "_kraken_cache", "_fastp_cache", "_file_mtimes", "_parse_locks",
    # sample_detector: both cleared by invalidate_sample_cache, which
    # clear_all_loader_caches and instrument.reset_caches both call. The
    # second name sat here for a year while nothing cleared it (audit
    # 2026-11-06, 37); the reset test below now pins both.
    "_sample_cache", "_file_mapping_cache",
    # classification_loaders: cleared by clear_report_frame_cache
    "_report_frame_cache", "_last_good_frame", "_latest_batch_memo",
    "_frame_refs", "_frame_key_by_path",
    # unreadable-report records: cleared by clear_report_frame_cache too
    "_unreadable_paths", "_unreadable_warned",
    # round-3 modules with their own registered clear functions
    "_cache",            # seqkit_batch_cache
    "_counts_cache", "_sample_memo",  # chopper_counts (clear_chopper_counts_cache, both paths)
    "_sample_accum",     # report_accumulation
    "_serving_since", "_last_warned",   # staleness
    "_breadth_cache",    # paf_coverage_parser (harness reset)
    "_length_cache",     # read_length_probe (capped + superseded in place)
    "_parser_singletons",  # blast_validation_parser (reset_validation_parsers)
    "_memo",             # organisms_memo (harness reset + epoch eviction)
    "_sample_lists",     # organisms_memo (clear_sample_organisms, both paths)
    "_TAXONOMY_CACHE",   # kraken2_helpers (harness reset + single-DB evict)
    "_batch_ids_memo",   # viewmodels/validation (clear_validation_memo, both paths)
    "_progress_memo",    # batch_progress (clear_batch_progress_memo, both paths)
    "_freshness_memo",   # freshness (clear_freshness_memo, both paths)
    "_checks_memo",      # core/workflow/on_demand_helpers (clear_checks_memo, both paths)
    "_table_memo",       # taxpasta_loader (clear_taxpasta_cache) and
                         # viewmodels/qc_table (clear_qc_table_memo), both paths
    "_notices_memo",     # viewmodels/notices (clear_notices_memo, both paths)
    "_sample_table_memo",  # viewmodels/dashboard (clear_sample_table_memo, both paths)
    "_charts_memo",      # viewmodels/qc_charts (clear_qc_charts_memo, both paths)
    "_snapshot_counts",  # viewmodels/qc_inputs (clear_processed_files_memo, both paths)
    "_view_memo",        # viewmodels/taxonomy (clear_taxonomy_memo),
                         # viewmodels/validation (clear_validation_memo) and
                         # viewmodels/validation_consensus (clear_consensus_memo), both paths
    "_parse_memo",       # viewmodels/validation_reads (clear_reads_memo, both paths)
    "_detail_memo",      # viewmodels/validation_coverage_detail (clear_coverage_detail_memo, both paths)
    "_input_scan_memo",  # viewmodels/configuration (clear_configuration_memo, both paths)
    "_estimate_memo",    # viewmodels/deployment (clear_estimate_memo, both paths)
    "_log_memo",         # core/workflow/acknowledgements (clear_ack_log_memo, both paths)
    "_payload_memo",     # viewmodels/validation (clear_validation_memo, both
                         # paths; an entry lives only while its view is memoised)
    # exempt: not caches
    "_parse_computing",     # viewmodels/validation_reads: locks of parses in flight, removed when each ends
    "_detail_computing",    # viewmodels/validation_coverage_detail: locks of derivations in flight, removed when each ends
    "_malformed_warned",    # paf_coverage_parser: warning dedup per file version, at most 256, cleared with the coverage detail memo
    "_computing",           # viewmodels/notices: locks of computations in flight, removed when each ends
    "_table_computing",     # viewmodels/dashboard and qc_table: locks of table builds in flight, removed when each ends
    "_charts_computing",    # viewmodels/qc_charts: locks of chart builds in flight, removed when each ends
    "_view_computing",      # viewmodels/taxonomy, validation and validation_consensus: locks of view builds in flight, removed when each ends
    "_logged_messages",     # viewmodels/taxonomy, validation, validation_reads, validation_coverage_detail and validation_consensus: log dedup, at most 64, cleared with the memo
    "_logged_failures",     # viewmodels/notices: log dedup, at most 8, cleared with the memo
    "_saturation_warned",   # once-per-path warning dedup, tiny, harmless
    "_fallback_served_paths",  # classification_loaders: transience marker, cleared with the frame cache
    "_tier_fallback_paths",    # classification_loaders: transience marker, cleared with the frame cache
    "_debounce_timestamps",  # qc: none
}

_ASSIGN_RE = re.compile(
    r"^(_[A-Za-z0-9_]+)\s*(?::[^=]+)?=\s*"
    r"(?:\{\}|OrderedDict\(\)|dict\(\)|set\(\))\s*$",
    re.MULTILINE,
)


class TestCacheInventory:
    def test_every_module_level_cache_is_covered(self):
        uncovered = []
        for rel in WATCHED_MODULES:
            src = (PKG / rel).read_text()
            for m in _ASSIGN_RE.finditer(src):
                name = m.group(1)
                if name not in COVERED_OR_EXEMPT:
                    uncovered.append(f"{rel}::{name}")
        assert not uncovered, (
            "Module-level cache(s) not in the covered inventory: "
            f"{uncovered}. Wire each into clear_all_loader_caches (run "
            "boundaries) and scripts/perf/instrument.reset_caches (cold "
            "cells), then add it to COVERED_OR_EXEMPT with a comment."
        )

    def test_run_boundary_reset_actually_empties_the_big_ones(self, tmp_path):
        from nanometa_live.core.utils import loader_utils
        from nanometa_live.core.utils import classification_loaders as cl
        from nanometa_live.core.utils import seqkit_batch_cache as sbc
        from nanometa_live.core.utils import report_accumulation as ra
        from nanometa_live.core.utils import sample_detector as sd

        loader_utils._kraken_cache["k"] = (0.0, None)
        sd._sample_cache["d"] = ((), [])
        sd._file_mapping_cache["d"] = ((), {})
        cl._report_frame_cache[("p", 1, 1)] = None
        cl._frame_refs[1] = [1, 1]
        sbc._cache[("p", 1, 1)] = None
        ra._sample_accum[("d", "s")] = ((), {}, [], [])
        loader_utils.clear_all_loader_caches()
        assert not loader_utils._kraken_cache
        assert not cl._report_frame_cache and not cl._frame_refs
        assert not sbc._cache
        assert not ra._sample_accum
        assert not sd._sample_cache
        assert not sd._file_mapping_cache, (
            "the inventory lists _file_mapping_cache as cleared at a run "
            "boundary; it must actually be cleared")
