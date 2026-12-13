"""The genome lists and the pipeline source of on-demand validation.

The run itself (cancel, failures, genome, command, outcome) is in
``tests/test_on_demand_run.py``.
"""

import json

import pytest

from nanometa_live.core.workflow import pathogen_genomes_store as store
from tests.on_demand_rig import Rig

pytestmark = pytest.mark.unit


class TestLaunchList:
    def test_it_names_the_one_organism(self, tmp_path):
        folder = tmp_path / "on_demand_validation"
        genome = tmp_path / "2.fasta"
        path, mapping = store.write_launch_list(folder, 2, genome)
        assert path == folder / "pathogen_genomes.launch.json"
        assert mapping == json.loads(path.read_text()) == {"2": str(genome)}
        assert [p.name for p in folder.iterdir()] == [path.name]


class TestPreviousAggregate:
    @pytest.fixture
    def folders(self, tmp_path):
        results = tmp_path / "results"
        (results / "validation").mkdir(parents=True)
        return results, results / "on_demand_validation"

    def test_a_copy_of_the_runs_aggregate_is_handed(self, folders):
        results, folder = folders
        data = {"results": {"barcode01": {"562": {"blast_hits": 4}}}}
        (results / "validation" / "validation_results.json").write_text(
            json.dumps(data))
        copy = store.write_previous_aggregate(results, folder)
        assert copy == folder / "previous_validation_results.json"
        assert json.loads(copy.read_text()) == data

    @pytest.mark.parametrize("content", [None, "{ not json", "[1]",
                                         '{"results": []}'])
    def test_no_readable_aggregate_hands_none_and_removes_a_stale_copy(
            self, folders, content):
        results, folder = folders
        if content is not None:
            (results / "validation" / "validation_results.json").write_text(
                content)
        folder.mkdir()
        stale = folder / "previous_validation_results.json"
        stale.write_text("{}")
        assert store.write_previous_aggregate(results, folder) is None
        assert not stale.exists()


class TestLaunchArgvResolvesThePipelineSource:
    """Field audit 2026-10-28, H4: the on-demand launcher placed the config
    value in argv verbatim, so a default install ran ``nextflow run
    remote:dev`` -- not a project name -- and every on-demand validation
    failed."""

    def _argv(self, tmp_path, monkeypatch, source):
        rig = Rig(tmp_path, monkeypatch)
        rig.genome(1392, "Bacillus anthracis")
        rig.config["pipeline_source"] = source
        from nanometa_live.core.workflow.on_demand_validator import (
            ValidationTarget)
        rig.validate(ValidationTarget(1392, "Bacillus anthracis", "blast"))
        return rig.launch()["argv"]

    def test_remote_dev_becomes_repo_and_revision(self, tmp_path, monkeypatch):
        argv = self._argv(tmp_path, monkeypatch, "remote:dev")
        assert argv[:4] == ["run", "foi-bioinformatics/nanometanf", "-r", "dev"]
        assert "remote:dev" not in argv

    def test_local_checkout_has_no_revision(self, tmp_path, monkeypatch):
        checkout = tmp_path / "nanometanf"
        checkout.mkdir()
        argv = self._argv(tmp_path, monkeypatch, str(checkout))
        assert argv[:2] == ["run", str(checkout)]
        assert "-r" not in argv
