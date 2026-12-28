"""A bundle import in a running app copies the bundle's taxid mappings into
the session's own project.

``import_bundle`` restores the mappings in the imported configuration's
project (``<home>/.nanometa/mappings``); the session keeps its own project
(``ConfigService.adopt_import``), whose mappings folder is the one the
running app reads. Without the copy the readiness rows "Database index" and
"Taxid mappings" failed until a relaunch with ``--config <home>/config.yaml``.
"""

from pathlib import Path

import pytest

from nanometa_live.core.taxonomy import live_mappings
from nanometa_live.core.workflow.bundle_adoption import _adopt_bundle_mappings


@pytest.fixture
def session(tmp_path, monkeypatch):
    project = tmp_path / "session_project"
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    monkeypatch.setattr(live_mappings, "_loaded_mappings_key", ("loaded",))
    return project / ".nanometa" / "mappings"


def _bundle_mappings(tmp_path, files):
    folder = tmp_path / "field_home" / ".nanometa" / "mappings"
    folder.mkdir(parents=True)
    for name, text in files.items():
        (folder / name).write_text(text)
    return folder


def test_missing_files_are_copied_and_the_mappings_are_loaded_again(
        tmp_path, session):
    imported = _bundle_mappings(tmp_path, {"H1_mappings.json": "bundle",
                                           "H1_index.json": "index"})
    sentence, color = _adopt_bundle_mappings({"mappings_path": str(imported)})
    assert (session / "H1_mappings.json").read_text() == "bundle"
    assert (session / "H1_index.json").read_text() == "index"
    assert color == "info"
    assert "2 taxid mapping files" in sentence
    # The next polling tick loads the configured database's mappings again.
    assert live_mappings._loaded_mappings_key is None


def test_a_file_the_session_holds_is_kept_and_named(tmp_path, session):
    session.mkdir(parents=True)
    (session / "H1_mappings.json").write_text("this machine's checks")
    imported = _bundle_mappings(tmp_path, {"H1_mappings.json": "bundle",
                                           "H1_index.json": "index"})
    sentence, color = _adopt_bundle_mappings({"mappings_path": str(imported)})
    assert (session / "H1_mappings.json").read_text() == "this machine's checks"
    assert (session / "H1_index.json").read_text() == "index"
    assert color == "warning"
    assert "H1_mappings.json" in sentence
    assert str(imported) in sentence


def test_an_identical_file_is_not_reported(tmp_path, session):
    session.mkdir(parents=True)
    (session / "H1_mappings.json").write_text("same")
    imported = _bundle_mappings(tmp_path, {"H1_mappings.json": "same"})
    assert _adopt_bundle_mappings({"mappings_path": str(imported)}) is None
    assert live_mappings._loaded_mappings_key == ("loaded",)


def test_the_sessions_own_folder_needs_no_copy(tmp_path, session):
    session.mkdir(parents=True)
    (session / "H1_mappings.json").write_text("x")
    assert _adopt_bundle_mappings({"mappings_path": str(session)}) is None


def test_a_reimport_into_the_sessions_folder_is_reported(tmp_path, session):
    """The import restored into the session's own folder (a relaunch with
    ``--config <home>/config.yaml`` made the import home the project):
    nothing is copied here, but what the import copied and kept is stated
    and the mappings are loaded again."""
    session.mkdir(parents=True)
    sentence, color = _adopt_bundle_mappings({
        "mappings_path": str(session),
        "mappings_copied": ["H2_index.json"],
        "mappings_kept": ["H1_mappings.json"],
    })
    assert color == "warning"
    assert "1 taxid mapping file was copied" in sentence
    assert "H1_mappings.json" in sentence and "from-bundle" in sentence
    assert live_mappings._loaded_mappings_key is None


def test_a_folder_that_cannot_be_listed_is_stated(tmp_path, session,
                                                  monkeypatch):
    imported = _bundle_mappings(tmp_path, {"H1_mappings.json": "bundle"})

    def refuse(self):
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "rglob", lambda self, pattern: refuse(self))
    sentence, color = _adopt_bundle_mappings({"mappings_path": str(imported)})
    assert color == "warning"
    assert "PermissionError" in sentence


def test_a_bundle_without_mappings_says_nothing(tmp_path, session):
    assert _adopt_bundle_mappings({}) is None
    assert _adopt_bundle_mappings(
        {"mappings_path": str(tmp_path / "absent")}) is None


def test_a_copy_that_fails_is_stated(tmp_path, session, monkeypatch):
    imported = _bundle_mappings(tmp_path, {"H1_mappings.json": "bundle"})

    def refuse(*_args, **_kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr("shutil.copy2", refuse)
    sentence, color = _adopt_bundle_mappings({"mappings_path": str(imported)})
    assert color == "warning"
    assert "PermissionError" in sentence
    assert not (session / "H1_mappings.json").exists()


def test_finalize_import_adopts_the_mappings():
    """Dash's finalize runs the shared adoption, which copies the mappings."""
    from nanometa_live.app.tabs import preparation_tab
    from nanometa_live.core.workflow import bundle_adoption

    adoption = Path(bundle_adoption.__file__).read_text()
    body = adoption.split("def adopt_imported_bundle(", 1)[1].split(
        "\ndef ", 1)[0]
    assert "_adopt_bundle_mappings" in body
    finalize = Path(preparation_tab.__file__).read_text().split(
        "def finalize_import(payload):", 1)[1].split("@app.callback", 1)[0]
    assert "adopt_imported_bundle(result, service, holder=\"dash\")" in finalize


def test_storage_locations_name_the_projects_mappings(tmp_path):
    """The Storage Locations table names the folders the app reads: the
    project's mappings and watchlists, not ``<data_dir>/mappings``."""
    from nanometa_live.app.callbacks.navigation import storage_zones

    rows = {name: path for name, path, _hint in storage_zones(
        str(tmp_path / "data"), {"project_dir": str(tmp_path / "proj")})}
    assert rows["Taxid mappings"] == str(tmp_path / "proj" / ".nanometa" / "mappings")
    assert rows["Watchlists"] == str(tmp_path / "proj" / ".nanometa" / "watchlists")
    rows = {name: path for name, path, _hint in storage_zones(
        str(tmp_path / "data"), {})}
    assert rows["Taxid mappings"] == str(tmp_path / "data" / "mappings")
