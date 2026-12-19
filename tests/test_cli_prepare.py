"""
Unit tests for nanometa_live/cli/prepare.py.

The CLI orchestrates offline-deployment prep. The subcommand handlers do heavy
filesystem/pipeline work, so tests exercise the parts that are safe in
isolation: the progress-bar formatter and the argparse dispatch in main()
(verifying subcommand routing, argument capture, and required-arg enforcement)
with the handlers mocked so nothing actually runs.
"""

from unittest.mock import patch

import pytest

from nanometa_live.cli import doctor as doctor_mod
from nanometa_live.cli import prepare as cli
from nanometa_live.cli.prepare import _progress_bar, main
from pathlib import Path


class TestProgressBar:
    def test_zero_percent_is_all_empty(self):
        bar = _progress_bar(0)
        assert bar.startswith("[")
        assert "#" not in bar
        assert "0.0%" in bar

    def test_full_is_all_filled(self):
        bar = _progress_bar(100, width=10)
        assert "#" * 10 in bar
        assert "100.0%" in bar

    def test_half_width(self):
        bar = _progress_bar(50, width=10)
        assert bar.count("#") == 5
        assert bar.count("-") == 5


class TestMainDispatch:
    def test_check_routes_to_check_handler(self):
        with patch.object(cli, "_check") as handler, \
             patch("sys.argv", ["nanometa-prepare", "check", "--config", "cfg.yaml"]):
            main()
        handler.assert_called_once()
        args = handler.call_args[0][0]
        assert args.config == "cfg.yaml"

    def test_deploy_captures_db_override(self):
        with patch.object(cli, "_deploy") as handler, \
             patch("sys.argv", [
                 "nanometa-prepare", "deploy",
                 "--config", "cfg.yaml", "--db", "/data/db",
             ]):
            main()
        args = handler.call_args[0][0]
        assert args.config == "cfg.yaml"
        assert args.db == "/data/db"

    def test_import_requires_db(self):
        with patch("sys.argv", ["nanometa-prepare", "import", "--bundle", "b.tar.gz"]):
            with pytest.raises(SystemExit):
                main()

    def test_missing_subcommand_errors(self):
        with patch("sys.argv", ["nanometa-prepare"]):
            with pytest.raises(SystemExit):
                main()

    def test_check_requires_config(self):
        with patch("sys.argv", ["nanometa-prepare", "check"]):
            with pytest.raises(SystemExit):
                main()


class _Args:
    """Lightweight argparse.Namespace stand-in for handler tests."""
    def __init__(self, **kw):
        self.__dict__.update(kw)


class TestCheckHandler:
    """Exercise the _check handler body (was uncovered -- dispatch tests mock it)."""

    def test_missing_config_exits_nonzero(self, capsys):
        args = _Args(config="/no/such/config.yaml", db=None, home=None)
        with pytest.raises(SystemExit) as exc:
            cli._check(args)
        assert exc.value.code == 1
        assert "not found" in capsys.readouterr().err.lower()

    def test_runs_readiness_and_reports_not_ready(self, capsys, tmp_path):
        # A minimal config with no Kraken2 DB -> readiness is NOT ready -> exit 1.
        cfg = tmp_path / "config.yaml"
        cfg.write_text("analysis_name: t\nkraken_db: ''\n")
        args = _Args(config=str(cfg), db=None, home=str(tmp_path / "home"))
        with pytest.raises(SystemExit) as exc:
            cli._check(args)
        out = capsys.readouterr().out
        assert "Readiness Check" in out
        assert "checks passed" in out
        assert exc.value.code == 1

    def test_db_override_is_applied(self, capsys, tmp_path):
        # The --db override should be injected into the config the checker sees.
        cfg = tmp_path / "config.yaml"
        cfg.write_text("analysis_name: t\n")
        args = _Args(config=str(cfg), db="/tmp/fake_kraken_db", home=str(tmp_path / "h"))
        captured = {}

        class _Report:
            checks = []
            ready = False
            def summary(self):
                return {"passed": 0, "total": 0, "critical_failures": 0, "warnings": 0}

        class _Checker:
            def check_readiness(self, config, home):
                captured["kraken_db"] = config.get("kraken_db")
                return _Report()

        with patch(
            "nanometa_live.core.workflow.readiness_checker.ReadinessChecker",
            _Checker,
        ):
            with pytest.raises(SystemExit):
                cli._check(args)
        assert captured["kraken_db"] == "/tmp/fake_kraken_db"


class TestTheProjectIsTheApps:
    """``deploy``, ``check`` and ``export`` resolve the project as the app
    does for the same ``--config`` (``resolve_project_dir``), set it in the
    environment and in the configuration, so the mappings the preparer
    builds, the readiness rows and the export read the folder the GUI reads
    (``<project>/.nanometa/mappings``). Without it a CLI preparation wrote
    ``<data_dir>/mappings``, which neither the GUI nor the export read."""

    def _capture_check(self, args):
        seen = {}

        class _Report:
            checks = []
            ready = True

            def summary(self):
                return {"passed": 0, "total": 0, "critical_failures": 0,
                        "warnings": 0}

        class _Checker:
            def check_readiness(self, config, home):
                from nanometa_live.core.utils.paths import (
                    get_mappings_dir_from_env,
                )
                seen["project_dir"] = config.get("project_dir")
                seen["mappings"] = get_mappings_dir_from_env()
                return _Report()

        with patch(
            "nanometa_live.core.workflow.readiness_checker.ReadinessChecker",
            _Checker,
        ), pytest.raises(SystemExit):
            cli._check(args)
        return seen

    def test_an_imported_home_is_its_own_project(self, tmp_path, monkeypatch):
        monkeypatch.delenv("NANOMETA_PROJECT_DIR", raising=False)
        home = tmp_path / "field_home"
        home.mkdir()
        cfg = home / "config.yaml"
        cfg.write_text(f"analysis_name: t\nproject_dir: {home}\n")
        seen = self._capture_check(_Args(config=str(cfg), db=None, home=None))
        assert seen["project_dir"] == str(home)
        assert seen["mappings"] == str(home / ".nanometa" / "mappings")

    def test_the_project_flag_wins(self, tmp_path, monkeypatch):
        monkeypatch.delenv("NANOMETA_PROJECT_DIR", raising=False)
        cfg = tmp_path / "config.yaml"
        cfg.write_text("analysis_name: t\n")
        project = tmp_path / "chosen"
        seen = self._capture_check(
            _Args(config=str(cfg), db=None, home=None, project=str(project)))
        assert seen["project_dir"] == str(project)
        assert seen["mappings"] == str(project / ".nanometa" / "mappings")

    def test_otherwise_the_default_project_of_the_config(self, tmp_path,
                                                         monkeypatch):
        monkeypatch.delenv("NANOMETA_PROJECT_DIR", raising=False)
        monkeypatch.setattr("nanometa_live.core.utils.paths.DEFAULT_PROJECTS_ROOT",
                            str(tmp_path / "projects"))
        cfg = tmp_path / "lab.yaml"
        cfg.write_text("kraken_db: ''\n")
        seen = self._capture_check(_Args(config=str(cfg), db=None, home=None))
        assert seen["project_dir"] == str(tmp_path / "projects" / "lab")

    def test_the_analysis_name_does_not_name_the_project(self, tmp_path,
                                                        monkeypatch):
        """The app names the project from the file's stem
        (``resolve_project_dir(..., config_path=...)``); the analysis name
        that ``create_default_config`` writes must not move the CLI to
        another project than the GUI launched with the same file."""
        monkeypatch.delenv("NANOMETA_PROJECT_DIR", raising=False)
        monkeypatch.setattr("nanometa_live.core.utils.paths.DEFAULT_PROJECTS_ROOT",
                            str(tmp_path / "projects"))
        cfg = tmp_path / "lab.yaml"
        cfg.write_text("analysis_name: Nanometa Live Analysis\n")
        seen = self._capture_check(_Args(config=str(cfg), db=None, home=None))
        assert seen["project_dir"] == str(tmp_path / "projects" / "lab")

    def test_the_project_option_is_parsed(self):
        captured = {}
        with patch("sys.argv", ["nanometa-prepare", "--project", "/p", "check",
                                "--config", "c.yaml"]), \
                patch.object(cli, "_ensure_data_dirs"), \
                patch.object(cli, "_check",
                             side_effect=lambda a: captured.update(vars(a))):
            main()
        assert captured["project"] == "/p"


class TestVerifyDispatch:
    def test_verify_routes_to_verify_handler(self):
        with patch.object(cli, "_verify") as handler, \
             patch("sys.argv", [
                 "nanometa-prepare", "verify", "--bundle", "b.tar.gz"]):
            main()
        args = handler.call_args[0][0]
        assert args.bundle == "b.tar.gz"
        assert args.db is None

    def test_verify_requires_bundle(self):
        with patch("sys.argv", ["nanometa-prepare", "verify"]):
            with pytest.raises(SystemExit):
                main()

    def test_verify_does_not_create_data_dirs(self):
        """verify must not touch the machine -- that is its whole point."""
        with patch.object(cli, "_verify"), \
             patch.object(cli, "_ensure_data_dirs") as ensure, \
             patch("sys.argv", [
                 "nanometa-prepare", "verify", "--bundle", "b.tar.gz"]):
            main()
        ensure.assert_not_called()

    def test_other_subcommands_do_create_data_dirs(self):
        with patch.object(cli, "_check"), \
             patch.object(cli, "_ensure_data_dirs") as ensure, \
             patch("sys.argv", [
                 "nanometa-prepare", "check", "--config", "cfg.yaml"]):
            main()
        ensure.assert_called_once()


class TestVerifyHandler:
    def test_missing_bundle_exits_nonzero(self, capsys):
        args = _Args(bundle="/no/such/bundle.tar.gz", db=None, home=None)
        with pytest.raises(SystemExit) as exc:
            cli._verify(args)
        assert exc.value.code == 1
        assert "not found" in capsys.readouterr().err.lower()

    def test_clean_bundle_exits_zero(self, capsys, tmp_path):
        bundle = tmp_path / "b.tar.gz"
        bundle.write_bytes(b"x")
        fake = {
            "success": True, "warnings": [], "blockers": [],
            "manifest": {"created": "2026-01-01", "creator": "op",
                         "checksums": {"a": "b"},
                         "build_platform": {"system": "Linux",
                                            "machine": "x86_64"}},
        }
        args = _Args(bundle=str(bundle), db=None, home=None)
        with patch(
            "nanometa_live.core.workflow.bundle_manager.BundleManager"
            ".verify_bundle",
            return_value=fake,
        ):
            with pytest.raises(SystemExit) as exc:
                cli._verify(args)
        out = capsys.readouterr().out
        assert exc.value.code == 0
        assert "Bundle verified" in out
        assert "Linux/x86_64" in out

    def test_failed_bundle_lists_mismatches_and_exits_one(self, capsys, tmp_path):
        bundle = tmp_path / "b.tar.gz"
        bundle.write_bytes(b"x")
        fake = {
            "success": False,
            "warnings": ["2 file(s) failed checksum verification"],
            "blockers": ["2 file(s) failed checksum verification"],
            "checksum_mismatches": ["genomes/1.fasta", "blast/2.fasta"],
            "manifest": {"created": "2026-01-01", "checksums": {}},
        }
        args = _Args(bundle=str(bundle), db=None, home=None)
        with patch(
            "nanometa_live.core.workflow.bundle_manager.BundleManager"
            ".verify_bundle",
            return_value=fake,
        ):
            with pytest.raises(SystemExit) as exc:
                cli._verify(args)
        out = capsys.readouterr().out
        assert exc.value.code == 1
        assert "genomes/1.fasta" in out
        assert "verification FAILED" in out


class TestJavaVersionLine:
    """`java -version` output is not reliably version-first."""

    def test_prefers_the_version_line_over_a_tool_options_banner(self):
        out = ('Picked up JAVA_TOOL_OPTIONS: -Dhttps.proxyHost=127.0.0.1\n'
               'openjdk version "17.0.9" 2023-10-17\n'
               'OpenJDK Runtime Environment (build 17.0.9+9)\n')
        assert doctor_mod._java_version_line(out) == \
            'openjdk version "17.0.9" 2023-10-17'

    def test_falls_back_to_the_first_line_and_tolerates_empty(self):
        assert doctor_mod._java_version_line("  Error: no JVM\n") == \
            "Error: no JVM"
        assert doctor_mod._java_version_line("") == ""


class TestDoctorHandler:
    """`check` needs a config; doctor answers 'is this fresh install sane?'."""

    def _run(self, tmp_path, *, nextflow, pipeline=None, make_home=True,
             java=True):
        args = _Args(home=str(tmp_path / "home"), pipeline=pipeline)
        if make_home:
            # main() runs _ensure_data_dirs before dispatch; the doctor's
            # data-directory check reports on that result.
            cli._ensure_data_dirs(args)

        def fake_which(name):
            if name == "nextflow":
                return "/usr/bin/nextflow" if nextflow else None
            if name in ("conda", "mamba"):
                return "/usr/bin/conda"
            return None

        java_result = (
            (True, "openjdk version \"17.0.9\"") if java
            else (False, "not found on PATH")
        )
        # The doctor's checks live in cli/doctor.py (split 2026-10-29), so
        # the patch must land on the module that looks the name up.
        with patch.object(doctor_mod.shutil, "which", side_effect=fake_which), \
             patch.object(doctor_mod, "_java_runtime_available",
                          return_value=java_result), \
             patch(
                 "nanometa_live.core.workflow.bundle_manager"
                 "._get_nextflow_version",
                 return_value="26.10.8 build 1",
             ):
            with pytest.raises(SystemExit) as exc:
                cli._doctor(args)
        return exc.value.code

    def test_missing_nextflow_fails(self, tmp_path, capsys):
        code = self._run(tmp_path, nextflow=False)
        out = capsys.readouterr().out
        assert code == 1
        assert "Nextflow" in out
        assert "not found on PATH" in out
        assert "Install is not ready" in out

    def test_healthy_install_passes(self, tmp_path, capsys):
        (tmp_path / "home").mkdir(parents=True)
        code = self._run(tmp_path, nextflow=True)
        out = capsys.readouterr().out
        assert code == 0, out
        assert "Install looks sane" in out

    def test_missing_java_fails_even_with_nextflow_present(self, tmp_path, capsys):
        """The field-laptop case: the launcher is there, the JVM is not.

        Nextflow cannot start without a Java Runtime, so doctor must not
        report the install as ready.
        """
        (tmp_path / "home").mkdir(parents=True)
        code = self._run(tmp_path, nextflow=True, java=False)
        out = capsys.readouterr().out
        assert code == 1, out
        assert "Java runtime" in out
        assert "Install is not ready" in out

    def test_pipeline_checkout_without_main_nf_fails(self, tmp_path, capsys):
        checkout = tmp_path / "checkout"
        checkout.mkdir()
        code = self._run(tmp_path, nextflow=True, pipeline=str(checkout))
        out = capsys.readouterr().out
        assert code == 1
        assert "main.nf" in out

    def test_pipeline_checkout_with_main_nf_passes(self, tmp_path, capsys):
        checkout = tmp_path / "checkout"
        checkout.mkdir()
        (checkout / "main.nf").write_text("workflow {}\n")
        code = self._run(tmp_path, nextflow=True, pipeline=str(checkout))
        assert code == 0, capsys.readouterr().out

    def test_doctor_requires_no_config(self):
        """The whole point: it parses without --config."""
        with patch.object(cli, "_doctor") as handler, \
             patch.object(cli, "_ensure_data_dirs"), \
             patch("sys.argv", ["nanometa-prepare", "doctor"]):
            main()
        handler.assert_called_once()


class TestEnsureDataDirs:
    def test_creates_layout_under_home(self, tmp_path):
        home = tmp_path / "fresh"
        cli._ensure_data_dirs(_Args(home=str(home)))
        assert (home / "cache").is_dir()
        assert (home / "genomes").is_dir()
        assert (home / "blast").is_dir()
        assert (home / "logs").is_dir()

    def test_falls_back_to_env_data_dir(self, tmp_path, monkeypatch):
        monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "envhome"))
        cli._ensure_data_dirs(_Args(home=None))
        assert (tmp_path / "envhome" / "cache").is_dir()

    def test_unwritable_home_warns_without_raising(self, tmp_path, capsys):
        blocker = tmp_path / "not_a_dir"
        blocker.write_text("regular file")
        cli._ensure_data_dirs(_Args(home=str(blocker / "sub")))
        assert "Could not create" in capsys.readouterr().err


class TestNextflowRuntimeCached:
    """Field audit 2026-10-28, H6: the doctor says whether the launcher's
    runtime jar is cached, i.e. whether a Start into a fresh NXF_HOME can
    work offline."""

    def test_cached_jar_passes(self, tmp_path):
        from nanometa_live.cli.prepare import nextflow_runtime_cached
        fw = tmp_path / "framework" / "26.04.0"; fw.mkdir(parents=True)
        (fw / "nextflow-26.04.0-one.jar").write_bytes(b"jar")
        ok, where = nextflow_runtime_cached("26.04.0 build 5903", nxf_home=str(tmp_path))
        assert ok and str(fw) == where

    def test_missing_jar_fails_naming_the_dir(self, tmp_path, monkeypatch):
        from nanometa_live.cli.prepare import nextflow_runtime_cached
        monkeypatch.setattr("shutil.which", lambda name: None)
        ok, where = nextflow_runtime_cached("26.04.0 build 5903", nxf_home=str(tmp_path))
        assert ok is False
        assert "26.04.0" in where and "framework" in where

    def test_unknown_version_is_not_checked(self, tmp_path):
        from nanometa_live.cli.prepare import nextflow_runtime_cached
        ok, where = nextflow_runtime_cached("not found", nxf_home=str(tmp_path))
        assert ok is False and "unknown" in where


class TestNfSchemaPluginCached:
    """nf-schema 3.0.0 (2026-10-29): the doctor says whether the plugin the
    pipeline pins is in the Nextflow plugin cache, which a GUI Start seeds
    each run's NXF_HOME from and a bundle export copies."""

    def _checkout(self, tmp_path, pin="3.0.0"):
        co = tmp_path / "nanometanf"; co.mkdir()
        (co / "nextflow.config").write_text(
            "plugins {\n    id 'nf-schema@%s' // validation\n}\n" % pin)
        return co

    def test_pin_is_read_from_the_checkout(self, tmp_path):
        from nanometa_live.cli.prepare import nf_schema_pin
        assert nf_schema_pin(self._checkout(tmp_path, "3.0.0")) == "3.0.0"
        assert nf_schema_pin(tmp_path / "missing") is None

    def test_cached_version_matches_the_pin(self, tmp_path):
        from nanometa_live.cli.prepare import nf_schema_plugin_status
        plugins = tmp_path / "plugins"; (plugins / "nf-schema-3.0.0").mkdir(parents=True)
        (plugins / "nf-schema-2.7.3").mkdir()
        required, cached, home = nf_schema_plugin_status(
            self._checkout(tmp_path), plugins_home=plugins)
        assert required == "3.0.0" and cached == ["2.7.3", "3.0.0"] and home == plugins

    def test_missing_plugin_is_a_warning_with_the_install_command(self, tmp_path, capsys):
        import argparse
        from nanometa_live.cli import prepare
        plugins = tmp_path / "plugins"; (plugins / "nf-schema-2.7.3").mkdir(parents=True)
        rows = []
        def report(name, ok, message, hint=None, fatal=True):
            rows.append((name, ok, message, hint, fatal))
        import nanometa_live.core.workflow.bundle_manager as bm
        orig = bm._nextflow_plugins_home
        bm._nextflow_plugins_home = lambda: plugins
        try:
            prepare._doctor_check_nf_schema_plugin(
                argparse.Namespace(pipeline=str(self._checkout(tmp_path))), report)
        finally:
            bm._nextflow_plugins_home = orig
        assert len(rows) == 1
        name, ok, message, hint, fatal = rows[0]
        assert name == "nf-schema plugin" and ok is False and fatal is False
        assert "3.0.0 required" in message and "2.7.3" in message
        assert "nextflow plugin install nf-schema@3.0.0" in hint

    def test_no_checkout_is_informational(self, tmp_path, capsys, monkeypatch):
        import argparse
        from nanometa_live.cli import prepare
        monkeypatch.setenv("NXF_ASSETS", str(tmp_path / "no-assets"))
        monkeypatch.setenv("NXF_PLUGINS_DIR", str(tmp_path / "no-plugins"))
        rows = []
        prepare._doctor_check_nf_schema_plugin(
            argparse.Namespace(pipeline=None),
            lambda *a, **k: rows.append(a))
        assert rows == []
        out = capsys.readouterr().out
        assert "nf-schema plugin" in out and "pipeline pin not known" in out


    def test_an_imported_installation_is_read_from_its_home(
            self, tmp_path, monkeypatch):
        """A bundle import restores the pipeline and the plugins under its
        home, and an offline Start points Nextflow at that plugin folder.
        The doctor looked only in ~/.nextflow and read "pin not known;
        cached: none" on the field machine (air-gapped rig, 2026-12-18)."""
        import argparse
        from nanometa_live.cli import prepare
        monkeypatch.setenv("NXF_ASSETS", str(tmp_path / "no-assets"))
        monkeypatch.setenv("NXF_PLUGINS_DIR", str(tmp_path / "no-plugins"))
        home = tmp_path / "home"
        home.mkdir()
        (self._checkout(tmp_path)).rename(home / "pipeline_source")
        (home / "nextflow_plugins" / "nf-schema-3.0.0").mkdir(parents=True)
        rows = []
        def report(name, ok, message, hint=None, fatal=True):
            rows.append((name, ok, message))
        prepare._doctor_check_nf_schema_plugin(
            argparse.Namespace(pipeline=None, home=str(home)), report)
        assert len(rows) == 1
        name, ok, message = rows[0]
        assert ok is True, message
        assert "3.0.0 required" in message and "cached: 3.0.0" in message


class TestDoctorFrontendBuild:
    """A missing frontend build is informational: Dash works without it."""

    def test_missing_build_is_an_info_row_naming_the_command(self, tmp_path, capsys):
        from nanometa_live.web import BUILD_COMMAND
        rows = []
        doctor_mod._doctor_check_frontend(
            lambda *a, **k: rows.append(a), dist=tmp_path / "absent")
        assert rows == []
        out = capsys.readouterr().out
        assert "Frontend build" in out and "INFO" in out and BUILD_COMMAND in out

    def test_present_build_passes(self, tmp_path):
        (tmp_path / "index.html").write_text("<html></html>")
        rows = []
        doctor_mod._doctor_check_frontend(
            lambda *a, **k: rows.append((a, k)), dist=tmp_path)
        assert len(rows) == 1 and rows[0][0][0] == "Frontend build"
        assert rows[0][0][1] is True


class TestImportHandlerRestartNote:
    """Final fix wave of plan 4b, S-m6: the CLI import states, as the GUI's
    does, that a restart uses the imported configuration only with
    --config, from the one definition."""

    def test_import_names_the_config_file_to_start_with(self, capsys, tmp_path):
        from nanometa_live.core.workflow.bundle_manager import IMPORT_RESTART_NOTE
        from nanometa_live.app.tabs import preparation_helpers
        bundle = tmp_path / "b.tar.gz"
        bundle.write_bytes(b"x")
        fake = {"success": True, "warnings": [], "manifest": {},
                "config_path": "/field/home/config.yaml"}
        args = _Args(bundle=str(bundle), db="/data/db", home=None, force=False)
        with patch("nanometa_live.core.workflow.bundle_manager.BundleManager"
                   ".import_bundle", return_value=fake):
            with pytest.raises(SystemExit) as exc:
                cli._import_bundle(args)
        assert exc.value.code == 0
        out = capsys.readouterr().out
        assert IMPORT_RESTART_NOTE.format(path="/field/home/config.yaml") in out
        assert preparation_helpers.IMPORT_RESTART_NOTE is IMPORT_RESTART_NOTE

    def test_an_import_without_a_config_file_names_none(self, capsys, tmp_path):
        bundle = tmp_path / "b.tar.gz"
        bundle.write_bytes(b"x")
        fake = {"success": True, "warnings": [], "manifest": {}}
        args = _Args(bundle=str(bundle), db="/data/db", home=None, force=False)
        with patch("nanometa_live.core.workflow.bundle_manager.BundleManager"
                   ".import_bundle", return_value=fake):
            with pytest.raises(SystemExit):
                cli._import_bundle(args)
        assert "--config" not in capsys.readouterr().out


def test_the_config_help_does_not_claim_a_last_session_load():
    """S-m5: boot is fresh (defaults or --config), never last-session.yaml;
    the --config help of both entry points says what happens."""
    from nanometa_live import nanometa_live as entry
    import argparse
    parser_help = []
    real = argparse.ArgumentParser.add_argument

    def record(self, *a, **k):
        if "--config" in a:
            parser_help.append(k.get("help", ""))
        return real(self, *a, **k)
    with patch.object(argparse.ArgumentParser, "add_argument", record), \
            patch("sys.argv", ["nanometa-live"]):
        entry.parse_arguments()
    assert parser_help and "last session" not in parser_help[0]
    assert parser_help[0] == "Path to an existing configuration file to load on startup"


class TestDeploySwitchesOnTheNamedWatchlists:
    """``deploy --watchlists`` switches the named lists on in the project's
    watchlist, through the watchlist service, before the preparation runs.
    It used to write ``config["watchlists"]``, a key nothing reads since
    plan 4d: on the air-gapped rig of 2026-12-18 ``--watchlists foodborne``
    prepared no genome at all ("No watchlist entries to map")."""

    @pytest.fixture
    def project(self, tmp_path, monkeypatch):
        from nanometa_live.core.watchlist.watchlist_manager import (
            reset_watchlist_manager,
        )
        monkeypatch.delenv("NANOMETA_PROJECT_DIR", raising=False)
        monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
        home = tmp_path / "home"
        home.mkdir()
        cfg = home / "config.yaml"
        cfg.write_text(f"analysis_name: t\nproject_dir: {home}\n"
                       f"data_dir: {tmp_path / 'data'}\n")
        reset_watchlist_manager()
        yield home, cfg
        reset_watchlist_manager()

    def _deploy(self, cfg, watchlists):
        seen = {}

        class _Preparer:
            def __init__(self, config, nanometa_home=None, progress_callback=None):
                self.config = config

            def run_all(self, skip_existing=True, on_record=None):
                from nanometa_live.core.watchlist.snapshot import (
                    watchlist_entries_snapshot,
                )
                seen["entries"] = [
                    e for e in watchlist_entries_snapshot(self.config)
                    if e.get("enabled")]
                return []

        args = _Args(config=str(cfg), db=None, home=None, project=None,
                     watchlists=watchlists, output=None, replace=False,
                     no_skip=False)
        with patch(
            "nanometa_live.core.workflow.mobile_lab_preparer.MobileLabPreparer",
            _Preparer,
        ), pytest.raises(SystemExit) as stop:
            cli._deploy(args)
        return stop.value.code, seen

    def test_the_named_list_is_switched_on_and_kept(self, project):
        import yaml
        home, cfg = project
        code, seen = self._deploy(cfg, "foodborne")
        assert code == 0
        names = {e["name"] for e in seen["entries"]}
        assert "Listeria monocytogenes" in names
        state = yaml.safe_load(
            (home / ".nanometa" / "watchlist_state.yaml").read_text())
        assert "foodborne" in state["enabled_lists"]

    def test_an_unknown_list_is_refused_before_the_preparation(self, project,
                                                               capsys):
        home, cfg = project
        code, seen = self._deploy(cfg, "no_such_list")
        assert code == 1
        assert "entries" not in seen
        assert "no_such_list" in capsys.readouterr().err
