"""The GUI refuses a nanometanf checkout below its parameter floor.

0.18.0 sends parameters that nanometanf < 1.10.0 does not declare; nf-schema
then fails the run with a message naming a parameter, not a version. The
checkout a remote source runs is under the launch's own Nextflow assets
root -- NXF_ASSETS, else NXF_HOME/assets, else
<results_output_directory>/.nextflow/assets for a GUI Start, else the
Nextflow default ~/.nextflow/assets -- which is only as new as the last
pull, so the check reads the version from that checkout.
"""

from pathlib import Path

import pytest

from nanometa_live.core.workflow import pipeline_compat as pc

pytestmark = pytest.mark.unit

NANOMETANF_CONFIG = """
params {
    version                      = false
    custom_config_version        = 'master'
}

manifest {
    name            = 'nanometanf'
    contributors    = [
        [name: 'A. Person', affiliation: 'FOI', contribution: ['author']],
    ]
    nextflowVersion = '>=26.04.0'
    version         = '1.10.1dev'
}
"""


class TestParseManifestVersion:
    def test_reads_the_manifest_block_not_params(self):
        assert pc.parse_manifest_version(NANOMETANF_CONFIG) == "1.10.1dev"

    def test_missing_manifest_is_none(self):
        assert pc.parse_manifest_version("params { version = false }") is None

    def test_double_quotes(self):
        text = 'manifest {\n  version = "1.10.0"\n}'
        assert pc.parse_manifest_version(text) == "1.10.0"


class TestVersionKey:
    def test_dev_is_before_its_release(self):
        assert pc.version_key("1.10.0dev") < pc.version_key("1.10.0")

    def test_next_dev_is_after_the_release(self):
        assert pc.version_key("1.10.1dev") > pc.version_key("1.10.0")

    def test_minor_ordering(self):
        assert pc.version_key("1.9.0") < pc.version_key("1.10.0")

    def test_leading_v_and_short_forms(self):
        assert pc.version_key("v1.10") == pc.version_key("1.10.0")


class TestNextflowAssetsRoot:
    """The four branches, in precedence order: NXF_ASSETS, NXF_HOME,
    config['results_output_directory'], then the Nextflow default."""

    def test_nxf_assets_env_wins(self, tmp_path, monkeypatch):
        monkeypatch.setenv("NXF_ASSETS", str(tmp_path))
        monkeypatch.setenv("NXF_HOME", str(tmp_path / "other"))
        assert pc.nextflow_assets_root({"results_output_directory": str(tmp_path / "results")}) == tmp_path

    def test_nxf_home_env_used_when_no_nxf_assets(self, tmp_path, monkeypatch):
        monkeypatch.delenv("NXF_ASSETS", raising=False)
        monkeypatch.setenv("NXF_HOME", str(tmp_path))
        assert pc.nextflow_assets_root() == tmp_path / "assets"

    def test_results_output_directory_used_when_no_env(self, tmp_path, monkeypatch):
        monkeypatch.delenv("NXF_ASSETS", raising=False)
        monkeypatch.delenv("NXF_HOME", raising=False)
        results = tmp_path / "results"
        config = {"results_output_directory": str(results)}
        assert pc.nextflow_assets_root(config) == results / ".nextflow" / "assets"

    def test_default_when_no_env_and_no_config(self, monkeypatch):
        monkeypatch.delenv("NXF_ASSETS", raising=False)
        monkeypatch.delenv("NXF_HOME", raising=False)
        assert pc.nextflow_assets_root() == Path("~/.nextflow/assets").expanduser()
        assert pc.nextflow_assets_root({}) == Path("~/.nextflow/assets").expanduser()
        assert (
            pc.nextflow_assets_root({"results_output_directory": ""})
            == Path("~/.nextflow/assets").expanduser()
        )


class TestResolvePipelineCheckout:
    def test_remote_resolves_to_nextflow_assets(self, monkeypatch):
        monkeypatch.delenv("NXF_ASSETS", raising=False)
        monkeypatch.delenv("NXF_HOME", raising=False)
        p = pc.resolve_pipeline_checkout("remote:dev")
        assert p == Path("~/.nextflow/assets/foi-bioinformatics/nanometanf").expanduser()

    def test_local_prefix_is_stripped(self, tmp_path):
        assert pc.resolve_pipeline_checkout(f"local:{tmp_path}") == tmp_path

    def test_bare_path(self, tmp_path):
        assert pc.resolve_pipeline_checkout(str(tmp_path)) == tmp_path

    def test_url_sources_are_not_resolved(self):
        assert pc.resolve_pipeline_checkout("https://github.com/x/y") is None

    def test_empty_is_none(self):
        assert pc.resolve_pipeline_checkout("") is None


def _checkout(tmp_path, version):
    (tmp_path / "main.nf").write_text("workflow { }\n")
    (tmp_path / "nextflow.config").write_text(
        f"manifest {{\n    name = 'nanometanf'\n    version = '{version}'\n}}\n"
    )
    return tmp_path


class TestCheckPipelineCompatibility:
    def test_ok_at_or_above_floor(self, tmp_path):
        v = pc.check_pipeline_compatibility(str(_checkout(tmp_path, "1.12.1")))
        assert v.status == "ok"
        assert v.found_version == "1.12.1"
        assert "1.12.1" in v.message

    def test_dev_checkout_of_the_floor_passes_the_default_floor(self, tmp_path):
        # nanometanf dev is 1.12.1dev: the checkout the floor names, untagged.
        v = pc.check_pipeline_compatibility(str(_checkout(tmp_path, "1.12.1dev")))
        assert v.status == "ok"

    def test_the_release_before_the_aggregate_carry_over_is_below_the_floor(
            self, tmp_path):
        # 1.12.0 does not know --validation_previous_aggregate and would
        # rebuild the aggregate over the one organism an on-demand check names.
        v = pc.check_pipeline_compatibility(str(_checkout(tmp_path, "1.12.0")))
        assert v.status == "too_old"

    def test_last_release_is_below_the_floor(self, tmp_path):
        # 1.11.0 refuses a digit-only sample_name and the single-taxid
        # on-demand call; the GUI sends both (audit 2026-11-06, finding 28).
        v = pc.check_pipeline_compatibility(str(_checkout(tmp_path, "1.11.0")))
        assert v.status == "too_old"

    def test_too_old_names_both_versions_and_the_fix(self, tmp_path):
        v = pc.check_pipeline_compatibility(str(_checkout(tmp_path, "1.4.1dev")))
        assert v.status == "too_old"
        assert "1.4.1dev" in v.message
        assert pc.NANOMETANF_MIN_VERSION in v.message
        assert str(tmp_path) in v.message

    def test_remote_reads_the_checkout_under_the_launch_results_dir(self, tmp_path, monkeypatch):
        monkeypatch.delenv("NXF_ASSETS", raising=False)
        monkeypatch.delenv("NXF_HOME", raising=False)
        results = tmp_path / "results"
        checkout = results / ".nextflow" / "assets" / "foi-bioinformatics" / "nanometanf"
        checkout.mkdir(parents=True)
        _checkout(checkout, "1.12.1dev")
        config = {"results_output_directory": str(results)}

        v = pc.check_pipeline_compatibility("remote:dev", config=config)

        assert v.status == "ok"
        assert v.found_version == "1.12.1dev"
        assert str(checkout) in v.message

    def test_too_old_remote_remedy_names_nxf_home_for_non_default_root(self, tmp_path, monkeypatch):
        monkeypatch.delenv("NXF_ASSETS", raising=False)
        monkeypatch.delenv("NXF_HOME", raising=False)
        results = tmp_path / "results"
        checkout = results / ".nextflow" / "assets" / "foi-bioinformatics" / "nanometanf"
        checkout.mkdir(parents=True)
        _checkout(checkout, "1.4.1dev")
        config = {"results_output_directory": str(results)}

        v = pc.check_pipeline_compatibility("remote:dev", config=config)

        assert v.status == "too_old"
        expected_home = results / ".nextflow"
        assert f"NXF_HOME={expected_home} nextflow pull foi-bioinformatics/nanometanf -r dev" in v.message

    def test_unknown_when_no_config(self, tmp_path):
        v = pc.check_pipeline_compatibility(str(tmp_path))
        assert v.status == "unknown"
        assert v.found_version is None
        assert pc.NANOMETANF_MIN_VERSION in v.message

    def test_unknown_when_manifest_has_no_version(self, tmp_path):
        (tmp_path / "nextflow.config").write_text("params { x = 1 }\n")
        v = pc.check_pipeline_compatibility(str(tmp_path))
        assert v.status == "unknown"

    def test_custom_floor(self, tmp_path):
        v = pc.check_pipeline_compatibility(str(_checkout(tmp_path, "1.10.0")), floor="1.11.0")
        assert v.status == "too_old"


class TestDevelopmentCheckoutOfTheFloor:
    """A pre-release of exactly the floor version is the checkout the floor
    names, just not yet tagged, so it must not be refused as too_old."""

    def test_dev_of_the_floor_is_ok_and_names_it_as_a_development_checkout(self, tmp_path):
        v = pc.check_pipeline_compatibility(
            str(_checkout(tmp_path, "1.11.0dev")), floor="1.11.0",
        )
        assert v.status == "ok"
        assert "development checkout" in v.message

    def test_dev_of_an_older_minor_stays_too_old(self, tmp_path):
        v = pc.check_pipeline_compatibility(
            str(_checkout(tmp_path, "1.10.1dev")), floor="1.11.0",
        )
        assert v.status == "too_old"

    def test_exact_floor_release_has_no_development_wording(self, tmp_path):
        v = pc.check_pipeline_compatibility(
            str(_checkout(tmp_path, "1.11.0")), floor="1.11.0",
        )
        assert v.status == "ok"
        assert "development" not in v.message
