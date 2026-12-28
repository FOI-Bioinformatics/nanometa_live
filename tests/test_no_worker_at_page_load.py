"""Opening a Dash page starts no background worker it does not need.

A background callback is a process of its own, and its ``running=`` clause is
applied to the page as soon as it is asked for. Two things start one without
a press (ruling R28 of plan 4g): ``dcc.Store(data=None)``, which writes
``data`` when it mounts and so fires every callback that reads it, whatever
``prevent_initial_call`` says, and a callback without
``prevent_initial_call``. The first opened the "Validating Entries" dialog on
every page load, and once left it open over the page.

The count in a browser: ``tests/e2e/test_dash_page_load.py``.
"""

from unittest.mock import MagicMock

import pytest
from dash import dcc

pytestmark = pytest.mark.callback

#: The jobs a page load is meant to start, each read-only.
MEANT_TO_RUN = {
    "check_internet_on_startup": "suggests offline mode when NCBI is out of reach",
    "populate_pipeline_branch_options": "fills the branch choice of the form",
}


@pytest.fixture
def full(sample_config, tmp_path):
    from nanometa_live.app.app import create_app
    return create_app(sample_config, str(tmp_path), MagicMock())


def _background(app):
    """(name, declaration) of every background callback of the app."""
    for spec in app._callback_list:
        held = app.callback_map[spec["output"]]
        if held.get("background"):
            yield held["callback"].__wrapped__.__name__, spec


def _layout(app) -> dict:
    return {component.id: component for component in app.layout._traverse()
            if isinstance(getattr(component, "id", None), str)}


def test_no_store_starts_a_worker_when_it_mounts(full):
    """Nor one that is kept over a reload: it writes the value it kept."""
    components, stores, wrong = _layout(full), 0, []
    for name, spec in _background(full):
        for wanted in spec["inputs"]:
            component = components[wanted["id"]]
            if name in MEANT_TO_RUN or not isinstance(component, dcc.Store):
                continue
            stores += 1
            props = component.to_plotly_json()["props"]
            if "data" in props or props.get("storage_type", "memory") != "memory":
                wrong.append(f"{name}: {wanted['id']}")
    assert stores > 20
    assert wrong == []


def test_no_worker_runs_as_an_initial_call(full):
    found = dict(_background(full))
    assert set(MEANT_TO_RUN) <= set(found)
    assert [name for name, spec in found.items()
            if not spec["prevent_initial_call"]
            and name not in MEANT_TO_RUN] == []


def test_what_a_page_load_starts_changes_nothing():
    from nanometa_live.app.utils.remote_gate import READ_ONLY_BACKGROUND_JOBS
    read_only = {name.rsplit(".", 1)[1] for name in READ_ONLY_BACKGROUND_JOBS}
    assert set(MEANT_TO_RUN) <= read_only
