"""The watchlist service: findings of plan 4d's final review (server seat).

Each test states one finding: a list switch with no readable state file
keeps every other list (C1), an edit records only what it changed (I2), a
verification's ids come from the copies it checks, an unremovable list
file has its own outcome, and the input checks never raise on a number
that is not finite.
"""

from __future__ import annotations

import pytest
import yaml

from nanometa_live.core.watchlist import service as svc
from nanometa_live.core.watchlist.add_checks import positive_int
from nanometa_live.core.watchlist.state_file import StateWriteError, read_state
from nanometa_live.core.watchlist.watchlist_manager import (
    _get_watchlist_loader,
    entry_ref,
)
from tests.test_watchlist_service import (  # noqa: F401  (fixture)
    ALPHA,
    GAMMA,
    PESTIS,
    TULARENSIS,
    _active_ids,
    _entry,
    _service,
    _state_path,
    _write_list,
    project,
)

pytestmark = pytest.mark.unit


def _with_gamma(project):
    _write_list(project / "watchlists", "gamma", GAMMA)
    _get_watchlist_loader().invalidate_cache()


# ---------------------------------------------------------------------------
# C1: a list switch with no readable state file keeps every other list
# ---------------------------------------------------------------------------


def test_a_list_switch_after_a_failed_seed_write_keeps_the_other_lists(project, monkeypatch):
    """Boot could not write the seeded state ("taken from the configuration
    for this session"): the first list switch must not drop the lists and
    species the session screens."""
    _with_gamma(project)
    real = svc.change_state
    calls = []

    def first_fails(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise StateWriteError(OSError(28, "No space left on device"))
        return real(*args, **kwargs)

    monkeypatch.setattr(svc, "change_state", first_fails)
    service, note = _service(project, {"enabled": True, "builtin": ["alpha"]})
    assert "could not be saved" in note.sentence
    assert not _state_path(project).exists()
    assert TULARENSIS in _active_ids(service)
    outcome = service.set_list_enabled("gamma", True)
    assert outcome.ok, outcome.sentence
    assert TULARENSIS in _active_ids(service)
    assert PESTIS in _active_ids(service)
    state = read_state(_state_path(project), svc.datetime.now()).state
    assert state.enabled_lists == ["alpha", "gamma"]


def test_a_list_switch_after_the_state_file_was_removed_keeps_the_other_lists(project):
    _with_gamma(project)
    service, _ = _service(project, {"enabled": True, "builtin": ["alpha"]})
    path = _state_path(project)
    path.unlink()
    path.with_name(path.name + ".previous").unlink(missing_ok=True)
    assert service.set_list_enabled("gamma", True).ok
    assert TULARENSIS in _active_ids(service)
    assert PESTIS in _active_ids(service)


def test_every_change_falls_back_to_the_held_state():
    """No other change copies the file's state alone: each falls back to
    the state the manager was loaded from."""
    import inspect

    from nanometa_live.core.watchlist import service_operations as ops
    source = inspect.getsource(ops)
    assert "_copy(held)" not in source
    assert source.count("_copy(held if held is not None else self._state)") >= 8


# ---------------------------------------------------------------------------
# I2: an edit records only the fields it changed
# ---------------------------------------------------------------------------


def _alpha_threshold(project, value):
    data = yaml.safe_load(yaml.safe_dump(ALPHA))
    for pathogen in data["pathogens"]:
        if pathogen["name"] == "Francisella tularensis":
            pathogen["alert_threshold"] = value
    _write_list(project / "watchlists", "alpha", data)
    _get_watchlist_loader().invalidate_cache()


def test_an_unchanged_save_records_no_override(project):
    service, _ = _service(project)
    assert service.set_list_enabled("alpha", True).ok
    opened = svc.entry_values(_entry(service, TULARENSIS))
    fields = {k: v for k, v in opened.items() if k != "enabled"}
    assert service.update_entry(TULARENSIS, fields, opened).ok
    assert service.state().overrides == []
    assert not _entry(service, TULARENSIS).user_override
    # A later release of the list that tightens the threshold takes effect.
    _alpha_threshold(project, 3)
    again, _ = _service(project)
    entry = _entry(again, TULARENSIS)
    assert entry.alert_threshold == 3 and not entry.user_override


def test_an_edit_of_the_notes_records_the_notes_only(project):
    service, _ = _service(project)
    assert service.set_list_enabled("alpha", True).ok
    opened = svc.entry_values(_entry(service, TULARENSIS))
    fields = {**{k: v for k, v in opened.items() if k != "enabled"},
              "notes": "seen in barcode06"}
    assert service.update_entry(TULARENSIS, fields, opened).ok
    assert [r["fields"] for r in service.state().overrides] == [
        {"notes": "seen in barcode06"}]
    _alpha_threshold(project, 3)
    again, _ = _service(project)
    entry = _entry(again, TULARENSIS)
    assert (entry.alert_threshold, entry.notes) == (3, "seen in barcode06")


def test_an_unchanged_save_keeps_an_existing_override(project):
    service, _ = _service(project)
    assert service.set_list_enabled("alpha", True).ok
    opened = svc.entry_values(_entry(service, TULARENSIS))
    assert service.update_entry(TULARENSIS, {"alert_threshold": 40}, opened).ok
    opened = svc.entry_values(_entry(service, TULARENSIS))
    fields = {k: v for k, v in opened.items() if k != "enabled"}
    assert service.update_entry(TULARENSIS, fields, opened).ok
    assert [r["fields"] for r in service.state().overrides] == [
        {"alert_threshold": 40}]
    assert _entry(service, TULARENSIS).alert_threshold == 40


# ---------------------------------------------------------------------------
# A verification's ids come from the copies it checks
# ---------------------------------------------------------------------------


def test_a_verification_names_each_copy_by_its_own_id(project, monkeypatch):
    """The snapshot of ids and the copies are two reads of the manager; a
    change between them must not pair one organism's id with another's
    copy."""
    service, _ = _service(project)
    assert service.set_list_enabled("alpha", True).ok
    manager = service.manager
    real = manager.entries_by_id

    def swapped():
        held = real()
        other = next(i for i in sorted(held) if i != TULARENSIS)
        held[TULARENSIS], held[other] = held[other], held[TULARENSIS]
        return held

    monkeypatch.setattr(manager, "entries_by_id", swapped)
    for wanted in (None, [TULARENSIS]):
        copy, targets = service.verification_copy(wanted)
        checked = copy.get_all_entries()
        for key, entry_id in targets:
            assert entry_ref(checked[key]).id == entry_id
        if wanted is None:
            assert len(targets) == 4
        else:
            assert [entry_id for _key, entry_id in targets] in ([], [TULARENSIS])
    monkeypatch.setattr(manager, "entries_by_id", real)
    _copy, targets = service.verification_copy([TULARENSIS])
    assert [entry_id for _key, entry_id in targets] == [TULARENSIS]


# ---------------------------------------------------------------------------
# A list switched off whose file could not be removed
# ---------------------------------------------------------------------------


def test_a_list_whose_file_cannot_be_removed_has_its_own_outcome(project, monkeypatch):
    user = project / ".nanometa" / "watchlists"
    path = _write_list(user, "uploaded", GAMMA)
    _get_watchlist_loader().invalidate_cache()
    service, _ = _service(project)
    assert service.adopt_imported_list(path).ok
    version = service.version
    real_unlink = type(path).unlink

    def refuse(self, *args, **kwargs):
        if self.name == "uploaded.yaml":
            raise PermissionError(13, "Permission denied")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(type(path), "unlink", refuse)
    outcome = service.delete_list("uploaded")
    assert (outcome.ok, outcome.code) == (False, svc.FILE_NOT_REMOVED)
    assert outcome.sentence == svc.FILE_NOT_REMOVED_SENTENCE.format(
        name="Gamma list", kind="PermissionError")
    assert "switched off" in outcome.sentence
    assert outcome.version != version
    assert "uploaded" not in service.state().enabled_lists
    assert PESTIS not in _active_ids(service)
    assert path.exists()


# ---------------------------------------------------------------------------
# A number that is not finite is not a whole number
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan"),
                                   "inf", "nan", "1e400", "-1e400", "Infinity"])
def test_a_number_that_is_not_finite_is_not_a_positive_int(value):
    assert positive_int(value) is None


def test_an_edit_or_addition_with_an_infinite_threshold_is_invalid(project):
    service, _ = _service(project)
    assert service.set_list_enabled("alpha", True).ok
    opened = svc.entry_values(_entry(service, TULARENSIS))
    for value in ("inf", "nan", "1e400", float("inf")):
        assert service.update_entry(TULARENSIS, {"alert_threshold": value},
                                    opened).code == "invalid"
        assert service.add_custom({"name": "Examplea", "alert_threshold": value}
                                  ).code == "invalid"
        assert service.add_custom({"name": "Examplea", "taxid": value}
                                  ).code == "invalid"


# ---------------------------------------------------------------------------
# A verification link names a host and carries no credentials
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", [
    "https://:443/",
    "https://www.ncbi.nlm.nih.gov@evil.example/",
    "https://user:secret@www.ncbi.nlm.nih.gov/taxonomy/263",
    "https://user@gtdb.ecogenomic.org/",
    "https://:pw@gtdb.ecogenomic.org/",
    "https://@gtdb.ecogenomic.org/",
    "https://[::1/",
])
def test_a_link_with_credentials_or_no_host_is_not_sent(value):
    from nanometa_live.viewmodels.watchlist_texts import https_link
    assert https_link(value) is None


def test_a_plain_https_link_is_still_sent():
    from nanometa_live.viewmodels.watchlist_texts import https_link
    for value in ("https://www.ncbi.nlm.nih.gov/taxonomy/263",
                  "https://gtdb.ecogenomic.org:443/searches?s=x",
                  "HTTPS://gtdb.ecogenomic.org/searches?s=x"):
        assert https_link(value) == value
