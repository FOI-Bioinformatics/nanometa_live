"""The genome lists and the pipeline source of on-demand validation.

The run itself (cancel, failures, genome, command, outcome) is in
``tests/test_on_demand_run.py``.
"""

import json
import threading

import pytest

from nanometa_live.core.workflow import pathogen_genomes_store as store
from tests.on_demand_rig import Rig

pytestmark = pytest.mark.unit


class TestPathogenGenomesLock:
    """W11: two writers of one results folder must not lose one another's
    taxid to a read-modify-write race on pathogen_genomes.json."""

    @pytest.fixture
    def genomes(self, tmp_path):
        def make(taxid):
            path = tmp_path / f"{taxid}.fasta"
            path.write_text(">x\nACGT\n")
            return path
        return make

    def test_concurrent_merges_preserve_every_taxid(self, tmp_path, genomes):
        folder = tmp_path / "on_demand_validation"
        taxids = list(range(1000, 1030))
        threads = [
            threading.Thread(target=store.add_taxid_to_pathogen_genomes,
                             args=(folder, t, genomes(t))) for t in taxids]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        assert set(store.load_pathogen_genomes(folder)) == {str(t) for t in taxids}

    def test_merge_preserves_prior_taxids(self, tmp_path, genomes):
        folder = tmp_path / "on_demand_validation"
        store.add_taxid_to_pathogen_genomes(folder, 1, genomes(1))
        path, mapping = store.add_taxid_to_pathogen_genomes(folder, 2, genomes(2))
        assert path is not None
        assert set(mapping) == {"1", "2"}

    def test_write_failure_returns_none_path_and_empty_mapping(
            self, tmp_path, genomes, monkeypatch):
        def _boom(*_args):
            raise OSError("disk full")

        monkeypatch.setattr(store, "save_pathogen_genomes", _boom)
        assert store.add_taxid_to_pathogen_genomes(
            tmp_path / "on_demand_validation", 1, genomes(1)) == (None, {})


class TestLaunchList:
    def test_it_leaves_the_cumulative_list_alone(self, tmp_path):
        folder = tmp_path / "on_demand_validation"
        folder.mkdir()
        one, two = tmp_path / "1.fasta", tmp_path / "2.fasta"
        one.write_text(">x\nACGT\n")
        two.write_text(">x\nACGT\n")
        cumulative = folder / "pathogen_genomes.json"
        cumulative.write_text(json.dumps({"1": str(one), "x": "damaged"}))
        before = cumulative.read_bytes()
        path, mapping = store.write_launch_list(folder, 2, two)
        assert path == folder / "pathogen_genomes.launch.json"
        assert mapping == json.loads(path.read_text()) == {
            "1": str(one), "2": str(two)}
        assert cumulative.read_bytes() == before


class TestLaunchArgvResolvesThePipelineSource:
    """Field audit 2026-10-28, H4: the on-demand launcher placed the config
    value in argv verbatim, so a default install ran ``nextflow run
    remote:dev`` -- not a project name -- and every on-demand validation
    failed."""

    def _argv(self, tmp_path, monkeypatch, source):
        rig = Rig(tmp_path, monkeypatch)
        rig.genome(1392)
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
