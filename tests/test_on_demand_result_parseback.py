"""On-demand validation must find the results its own run produced, and must
not shrink the main run's.

Two defects from the 2026-08-18 release check:

1. The Organisms tab's aggregate-scope token was used as a literal sample
   name, so a successful validation of a multiplexed run was reported as
   having no result. The engine now answers with every sample
   (``test_on_demand_run.py::test_the_outcome_holds_every_samples_published_result``)
   and the token is dropped where the sample in view is chosen.

2. The cumulative on-demand list started empty instead of seeding from the
   main run's ``pipeline_input/pathogen_genomes.json``. The pipeline rebuilds
   ``validation/validation_results.json`` over exactly the taxids it is
   handed, so the first on-demand call shrank the aggregate to its single
   taxid, silently dropping every main-run validation from the exported raw
   file.
"""

import json

import pytest

from nanometa_live.core.workflow import pathogen_genomes_store as store
from nanometa_live.core.workflow.on_demand_helpers import _normalise_sample_filter
from tests.on_demand_rig import Rig

pytestmark = pytest.mark.unit


class TestNormaliseSampleFilter:
    @pytest.mark.parametrize("token", ["all", "All", "ALL", "All Samples",
                                       "all samples", "", None])
    def test_aggregate_tokens_mean_no_filter(self, token):
        assert _normalise_sample_filter(token) is None

    def test_real_sample_name_passes_through(self):
        assert _normalise_sample_filter("barcode11") == "barcode11"


class TestPathogenGenomesSeededFromMainRun:
    def _seed(self, rig, mapping):
        folder = rig.results / "pipeline_input"
        folder.mkdir(parents=True)
        (folder / "pathogen_genomes.json").write_text(json.dumps(mapping))

    def test_first_call_unions_with_pipeline_input(self, tmp_path, monkeypatch):
        rig = Rig(tmp_path, monkeypatch)
        seeded = str(rig.genome(4007187))
        self._seed(rig, {"4007187": seeded})
        mine = str(rig.genome(263))
        rig.validate()
        # The launch and, after the success, the cumulative list hold both.
        assert rig.flag("--taxids_to_validate") == "263,4007187"
        assert rig.launch()["genomes"] == {"263": mine, "4007187": seeded}
        assert rig.cumulative() == {"263": mine, "4007187": seeded}

    def test_seed_entries_with_missing_genomes_are_dropped(
            self, tmp_path, monkeypatch):
        rig = Rig(tmp_path, monkeypatch)
        self._seed(rig, {"4007187": str(tmp_path / "gone.fasta")})
        genome = rig.genome(263)
        _, mapping = store.add_taxid_to_pathogen_genomes(
            rig.results / "on_demand_validation", 263, genome)
        assert set(mapping) == {"263"}, (
            "a seed entry whose genome no longer exists must be dropped -- "
            "nanometanf fails on a pathogen_genomes path it cannot stage"
        )
