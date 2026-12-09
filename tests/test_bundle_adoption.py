"""One adoption of an imported bundle (plan 4f, decisions 9 and 16).

``adopt_imported_bundle`` is what the ``/v2`` import job and Dash's finalize
both run in the app's process: offline mode, the watchlist, the mappings,
the configuration, the import records and the follow of the mappings, in
that order. It never raises: a failed step is a note naming the
exception's type, and the later steps still run.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from nanometa_live.core.taxonomy import live_mappings
from nanometa_live.core.taxonomy.taxid_mapping import get_database_hash
from nanometa_live.core.workflow import bundle_adoption
from nanometa_live.core.workflow.bundle_adoption import (
    IMPORTED_RECORD,
    RECORDS_NOT_WRITTEN,
    AdoptionNote,
    adopt_imported_bundle,
    record_imported_index,
)
from nanometa_live.core.workflow.bundle_import_marker import IMPORT_WHAT
from nanometa_live.core.workflow.preparation_state import (
    preparation_lock,
    read_records,
)


class _Refused:
    ok = False
    refusal = SimpleNamespace(message="The configuration could not be changed: X.",
                              level="danger")


class _Service:
    """A configuration service that records the import it was handed."""

    def __init__(self, calls, held, answer=None):
        self.calls = calls
        self.held = dict(held)
        self.answer = answer

    def adopt_import(self, config, source_name=None):
        self.calls.append(("adopt_import", source_name))
        if self.answer is not None:
            return self.answer
        self.held = dict(config)
        return SimpleNamespace(ok=True, refusal=None)

    def effective_config(self, status=None):
        return dict(self.held)


def _result(**extra):
    result = {"success": True, "imported_config": {"offline_mode": True},
              "config_path": "/field/home/config.yaml", "manifest": {}}
    result.update(extra)
    return result


def test_adoption_runs_in_order_and_states_each_step():
    calls = []
    service = _Service(calls, {}, answer=_Refused())
    with patch("nanometa_live.app.app._init_offline_mode",
               side_effect=lambda on: calls.append(("offline", on))), \
            patch.object(bundle_adoption, "_adopt_bundle_watchlist",
                         side_effect=lambda r: calls.append(("watchlist",))
                         or ("The watchlist was adopted.", "info")), \
            patch.object(bundle_adoption, "_adopt_bundle_mappings",
                         side_effect=lambda r, **_: calls.append(("mappings",))
                         or ("2 mapping files were copied.", "warning")), \
            patch.object(live_mappings, "after_preparation",
                         side_effect=lambda c: calls.append(("follow",))):
        notes = adopt_imported_bundle(_result(), service, holder="dash")
    assert calls == [("offline", True), ("watchlist",), ("mappings",),
                     ("adopt_import", "config.yaml"), ("follow",)]
    assert notes == [
        AdoptionNote("The watchlist was adopted.", "info"),
        AdoptionNote("2 mapping files were copied.", "warning"),
        AdoptionNote("The configuration could not be changed: X.", "danger"),
    ]


def test_a_failed_step_is_a_danger_note_and_the_rest_run():
    calls = []
    service = _Service(calls, {})

    def broken(_result):
        raise PermissionError("denied: /secret/path")

    with patch("nanometa_live.app.app._init_offline_mode"), \
            patch.object(bundle_adoption, "_adopt_bundle_watchlist", broken), \
            patch.object(bundle_adoption, "_adopt_bundle_mappings",
                         return_value=None), \
            patch.object(live_mappings, "after_preparation",
                         side_effect=lambda c: calls.append(("follow",))):
        notes = adopt_imported_bundle(_result(), service, holder="dash")
    assert [n.level for n in notes] == ["danger"]
    assert "PermissionError" in notes[0].sentence
    assert "/secret/path" not in notes[0].sentence
    assert ("adopt_import", "config.yaml") in calls and ("follow",) in calls


def test_a_failed_import_adopts_nothing():
    with patch("nanometa_live.app.app._init_offline_mode") as init, \
            patch.object(bundle_adoption, "_adopt_bundle_watchlist") as wl:
        assert adopt_imported_bundle({"success": False}, None,
                                     holder="dash") == []
    assert not init.called and not wl.called


def test_an_import_without_a_configuration_only_switches_offline_mode_on():
    with patch("nanometa_live.app.app._init_offline_mode") as init, \
            patch.object(bundle_adoption, "_adopt_bundle_watchlist") as wl:
        assert adopt_imported_bundle({"success": True}, None,
                                     holder="dash") == []
    init.assert_called_once_with(True)
    assert not wl.called


# -- the import records (decision 16) ----------------------------------------

@pytest.fixture
def installation(tmp_path, monkeypatch):
    """A Kraken2 database, the session's project and its mappings folder."""
    project = tmp_path / "project"
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    db = tmp_path / "db"
    db.mkdir()
    (db / "hash.k2d").write_bytes(b"k2d" * 100)
    mappings = project / ".nanometa" / "mappings"
    mappings.mkdir(parents=True)
    (mappings / f"{get_database_hash(str(db))}_mappings.json").write_text("{}")
    config = {"kraken_db": str(db), "data_dir": str(tmp_path / "data"),
              "project_dir": str(project)}
    return SimpleNamespace(db=db, project=project, mappings=mappings,
                           config=config,
                           state=project / ".nanometa",
                           data=tmp_path / "data")


def _adopt(installation, **extra):
    service = _Service([], installation.config)
    result = _result(imported_config=dict(installation.config),
                     manifest={"creation_date": "2026-12-01 10:15"}, **extra)
    with patch("nanometa_live.app.app._init_offline_mode"), \
            patch.object(bundle_adoption, "_adopt_bundle_watchlist",
                         return_value=None), \
            patch.object(bundle_adoption, "_adopt_bundle_mappings",
                         return_value=None), \
            patch.object(live_mappings, "after_preparation"):
        return adopt_imported_bundle(result, service, holder="dash")


def test_adoption_writes_the_import_records_only_without_a_mismatch(installation):
    assert _adopt(installation, db_hash_mismatch=True) == []
    assert read_records(installation.state) == {}

    assert _adopt(installation) == []
    records = read_records(installation.state)
    sentence = IMPORTED_RECORD.format(date="2026-12-01 10:15")
    assert sentence == "Imported from a bundle built on 2026-12-01 10:15."
    assert {k: (r.level, r.sentence) for k, r in records.items()} == {
        "build_index": ("done", sentence),
        "generate_mappings": ("done", sentence),
    }


def test_no_record_without_the_databases_mapping_file(installation):
    for path in installation.mappings.iterdir():
        path.unlink()
    assert _adopt(installation) == []
    assert read_records(installation.state) == {}


def test_a_busy_lock_writes_no_record_and_says_so(installation):
    with preparation_lock(installation.data, "v2", "Export bundle"):
        notes = _adopt(installation)
    assert notes == [AdoptionNote(RECORDS_NOT_WRITTEN, "info")]
    assert read_records(installation.state) == {}


def test_a_caller_holding_the_lock_writes_the_records(installation):
    service = _Service([], installation.config)
    result = _result(imported_config=dict(installation.config))
    with preparation_lock(installation.data, "v2", IMPORT_WHAT), \
            patch("nanometa_live.app.app._init_offline_mode"), \
            patch.object(bundle_adoption, "_adopt_bundle_watchlist",
                         return_value=None), \
            patch.object(bundle_adoption, "_adopt_bundle_mappings",
                         return_value=None), \
            patch.object(live_mappings, "after_preparation"):
        notes = adopt_imported_bundle(result, service, holder="v2",
                                      lock_held=True)
    assert notes == []
    assert read_records(installation.state)["build_index"].sentence == (
        "Imported from a bundle built on an unknown date.")


def test_the_import_records_move_the_records_file(installation):
    """The records file moving is what makes an open Dash Preparation tab's
    follow gate give its mapping Stores the collection in use."""
    from nanometa_live.app.tabs.preparation_follow import follow_stamps

    before = follow_stamps(installation.config)["records"]
    _adopt(installation)
    after = follow_stamps(installation.config)["records"]
    assert before is None and after is not None


def test_a_refused_configuration_writes_no_import_record(installation):
    """The records say the index came from the bundle: when the session's
    configuration was not replaced (its database may be another), they
    would be false."""
    service = _Service([], installation.config, answer=_Refused())
    result = _result(imported_config=dict(installation.config))
    with patch("nanometa_live.app.app._init_offline_mode"), \
            patch.object(bundle_adoption, "_adopt_bundle_watchlist",
                         return_value=None), \
            patch.object(bundle_adoption, "_adopt_bundle_mappings",
                         return_value=None), \
            patch.object(live_mappings, "after_preparation"):
        notes = adopt_imported_bundle(result, service, holder="dash")
    assert [n.level for n in notes] == ["danger"]
    assert read_records(installation.state) == {}


def test_a_mappings_file_the_session_kept_writes_no_import_record(
        installation, tmp_path):
    """The session held the configured database's mappings file with other
    content and kept it: the file in use is this machine's, not the
    bundle's, so no record says it was imported."""
    name = f"{get_database_hash(str(installation.db))}_mappings.json"
    bundle = tmp_path / "field" / ".nanometa" / "mappings"
    bundle.mkdir(parents=True)
    (bundle / name).write_text('{"from": "bundle"}')
    service = _Service([], installation.config)
    result = _result(imported_config=dict(installation.config),
                     mappings_path=str(bundle))
    with patch("nanometa_live.app.app._init_offline_mode"), \
            patch.object(bundle_adoption, "_adopt_bundle_watchlist",
                         return_value=None), \
            patch.object(live_mappings, "after_preparation"):
        notes = adopt_imported_bundle(result, service, holder="dash")
    assert [n.level for n in notes] == ["warning"]
    assert name in notes[0].sentence
    assert (installation.mappings / name).read_text() == "{}"
    assert read_records(installation.state) == {}


def test_the_command_line_writes_no_record_for_a_kept_mappings_file(
        installation):
    """``nanometa-prepare import`` restores into the imported home; a
    mappings file that home already held with other content is kept
    (``mappings_kept``) and no import record is written."""
    from nanometa_live.cli.prepare import _record_import

    name = f"{get_database_hash(str(installation.db))}_mappings.json"
    result = _result(imported_config=dict(installation.config),
                     mappings_path=str(installation.mappings),
                     mappings_kept=[name])
    _record_import(result)
    assert read_records(installation.state) == {}
    _record_import(dict(result, mappings_kept=[]))
    assert sorted(read_records(installation.state)) == [
        "build_index", "generate_mappings"]


def test_record_imported_index_writes_two_done_records(tmp_path):
    record_imported_index(tmp_path, {"creation_date": "2026-11-30 08:00"})
    records = read_records(tmp_path)
    assert sorted(records) == ["build_index", "generate_mappings"]
    assert all(r.level == "done" for r in records.values())


def test_no_dash_module_defines_the_adoption():
    app = Path(bundle_adoption.__file__).resolve().parents[2] / "app"
    for path in app.rglob("*.py"):
        text = path.read_text()
        assert "def _adopt_bundle_watchlist" not in text, path
        assert "def _adopt_bundle_mappings" not in text, path
