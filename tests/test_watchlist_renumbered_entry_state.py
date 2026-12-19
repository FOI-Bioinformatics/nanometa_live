"""An entry whose NCBI taxid was corrected, met by an older state file.

An entry is named in the state file by a stable id made of its taxid, its
database taxid and its name, so correcting a taxid in a shipped list (NCBI
merged 5085 into 746128 for *Aspergillus fumigatus*) gives the entry a new
id. These tests state what an operator sees: the entry is screened again,
and the old record is kept and stated, not applied to any entry.
"""

from __future__ import annotations

import pytest
import yaml

from nanometa_live.core.watchlist.service import (
    WatchlistService,
    reset_watchlist_service,
)
from nanometa_live.core.watchlist.state_file import EntryRef, stable_entry_id
from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistManager,
    _get_watchlist_loader,
    reset_watchlist_manager,
)

pytestmark = pytest.mark.unit

#: (entry, old taxid, new taxid, list that holds it). The first is the
#: shipped respiratory list itself; the second stands for an example list
#: copied into a project (an example list is a file to import, not a list
#: the application discovers).
CASES = [
    ("Aspergillus fumigatus", 5085, 746128, "respiratory"),
    ("Orthoflavivirus zikaense", 3048448, 3048459, "copied_example"),
]


@pytest.fixture
def project(tmp_path, monkeypatch):
    project = tmp_path / "project"
    data = tmp_path / "data"
    project.mkdir()
    data.mkdir()
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(data))
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    loader = _get_watchlist_loader()
    loader.invalidate_cache()
    reset_watchlist_manager()
    reset_watchlist_service()
    yield project
    reset_watchlist_service()
    reset_watchlist_manager()
    loader.set_project_dir(None)
    loader.invalidate_cache()


def _boot(project, name, taxid, list_id, old):
    if list_id == "copied_example":
        lists = project / "watchlists"
        lists.mkdir()
        (lists / f"{list_id}.yaml").write_text(yaml.safe_dump({
            "version": "2.0", "metadata": {"name": "Copied"},
            "pathogens": [{"name": name, "taxid_ncbi": taxid,
                           "threat_level": "high", "alert_threshold": 10}]}))
    state = project / ".nanometa" / "watchlist_state.yaml"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(yaml.safe_dump({
        "schema": 1, "enabled_lists": [list_id],
        "disabled": [EntryRef(old, None, name).to_yaml()] if old else [],
        "custom": [], "overrides": [], "verification": []}))
    service = WatchlistService(manager=WatchlistManager())
    note = service.boot({"project_dir": str(project),
                         "data_dir": str(project.parent / "data")})
    return service, note


def _active_names(service):
    return {e.name for e in service.manager.get_active_entries().values()}


@pytest.mark.parametrize("name,old,new,list_id", CASES)
def test_the_entry_is_screened_again_and_the_old_record_is_stated(
        project, name, old, new, list_id):
    service, note = _boot(project, name, new, list_id, old)
    assert name in _active_names(service), "the entry is switched on again"
    assert [ref.id for ref in note.unresolved] == [
        stable_entry_id(old, None, name)]
    assert note.sentence and name in note.sentence
    # The record stays in the file: nothing is lost, nothing is applied.
    assert [r.id for r in service.state().disabled] == [
        stable_entry_id(old, None, name)]


@pytest.mark.parametrize("name,old,new,list_id", CASES)
def test_a_project_without_the_old_record_is_told_nothing(
        project, name, old, new, list_id):
    service, note = _boot(project, name, new, list_id, None)
    assert name in _active_names(service)
    assert note.unresolved == []
