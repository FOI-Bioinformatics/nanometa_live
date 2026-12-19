"""
Shared helpers for Dash callback / component tests.

Centralises the callback-extraction and component-tree utilities that were
previously copy-pasted across test_core_callbacks, test_config_tab,
test_watchlist_tab, test_start_stop_callbacks, test_deep_callbacks,
test_components_smoke and test_layouts_structure. Importable from any test
because pytest puts the tests/ directory on sys.path.

The extraction approach (walk app.callback_map, unwrap the add_context
decorator via __wrapped__) is inherently coupled to Dash internals; keeping it
in one place means a Dash-version change is a single-file fix rather than a
seven-file sweep.
"""

from contextlib import contextmanager
from unittest.mock import MagicMock

from dash.development.base_component import Component


def get_callback_fn(app, output_id, *, input_contains=None):
    """Return the unwrapped callback whose output set includes ``output_id``.

    When several callbacks share an output (allow_duplicate), pass
    ``input_contains`` to disambiguate by an input component id substring.
    Raises AssertionError if no unique-enough match is found.
    """
    cands = []
    exact = []
    for cb_id, spec in app.callback_map.items():
        if output_id not in cb_id:
            continue
        if input_contains is not None:
            ids = []
            for i in spec.get("inputs", []):
                cid = i.get("id") if isinstance(i, dict) else getattr(i, "component_id", None)
                ids.append(str(cid))
            if not any(input_contains in x for x in ids):
                continue
            # An exact component-id match beats a substring match, so
            # "watchlist-upload" selects the upload callback even though
            # "watchlist-upload-replace-btn" also contains the substring.
            if any(input_contains == x for x in ids):
                exact.append(spec)
        cands.append(spec)
    if exact:
        cands = exact
    assert cands, f"no callback for output {output_id!r} (input_contains={input_contains!r})"
    fn = cands[0]["callback"]
    return getattr(fn, "__wrapped__", fn)


def make_callback_app(register_callbacks):
    """Build a throwaway Dash app with a module's callbacks registered, ready for
    :func:`get_callback_fn` extraction.

    Replaces the three-line app fixture every callback-test module copy-pasted
    (``app = Dash(...); register_<tab>_callbacks(app); return app`` -- only the
    ``register_*`` function differed). Use it in a one-line fixture::

        @pytest.fixture
        def main_app():
            return make_callback_app(register_main_callbacks)
    """
    import dash_bootstrap_components as dbc
    from dash import Dash

    app = Dash(
        __name__,
        external_stylesheets=[dbc.themes.BOOTSTRAP],
        suppress_callback_exceptions=True,
    )
    register_callbacks(app)
    return app


@contextmanager
def ctx_with(triggered_id):
    """Patch the dash callback context's triggered_id for the duration.

    Patches ``dash.ctx`` directly. Callbacks reference the context as
    ``dash.ctx`` (resolved as an attribute of the ``dash`` module at call
    time) rather than binding a module-local ``ctx`` name, so a single
    patch on ``dash.ctx`` reaches callbacks regardless of which
    ``callbacks/`` submodule they are defined in.
    """
    from unittest.mock import patch
    import dash

    with patch.object(dash, "ctx", MagicMock(triggered_id=triggered_id)):
        yield


def apply_list_patch(value, patch):
    """Apply a ``dash.Patch`` of Append and Delete operations to a list, as
    dash-renderer applies it to the property's current value."""
    from dash import Patch

    assert isinstance(patch, Patch), f"expected a Patch, got {patch!r}"
    result = list(value)
    for op in patch.to_plotly_json()["operations"]:
        if op["operation"] == "Append" and op["location"] == []:
            result.append(op["params"]["value"])
        elif op["operation"] == "Delete" and len(op["location"]) == 1:
            del result[op["location"][0]]
        else:
            raise AssertionError(f"unexpected patch operation {op}")
    return result


def collect_string_ids(component, acc=None):
    """Recursively collect string ids from a Dash component tree."""
    if acc is None:
        acc = []
    cid = getattr(component, "id", None)
    if isinstance(cid, str):
        acc.append(cid)
    children = getattr(component, "children", None)
    if isinstance(children, (list, tuple)):
        for c in children:
            if isinstance(c, Component):
                collect_string_ids(c, acc)
    elif isinstance(children, Component):
        collect_string_ids(children, acc)
    return acc


def assert_no_duplicate_ids(component):
    """Assert a component tree carries no duplicate string ids."""
    ids = collect_string_ids(component)
    dupes = {i for i in ids if ids.count(i) > 1}
    assert not dupes, f"duplicate ids: {dupes}"


def build_config_from_form(current_config, **form):
    """``(config, errors)`` a Dash Configuration form's widget values give
    over ``current_config``: the configuration ``parse_config_values`` builds
    (what ``ConfigService.apply`` holds after a Dash Apply of the form), or
    None and the refused fields' sentences in the form's order.

    Moved here from ``app/tabs/config_tab_helpers.py`` in plan 4b (Task 6):
    Dash's Apply sends ``form_config_values`` to the configuration service,
    which parses them, so the composition has no caller outside the tests.
    """
    from nanometa_live.app.tabs.config_tab_helpers import form_config_values
    from nanometa_live.viewmodels.configuration_apply import parse_config_values

    config, refusal = parse_config_values(form_config_values(**form), current_config)
    if refusal is not None:
        return None, list(refusal.fields.values())
    return config, []


def hold_config(config, backend=None, source_name=None):
    """Register a configuration service holding ``config`` for this process
    and return it. Dash's controls act on the service's configuration (plan
    4b), so a test that calls them hands its configuration to one; the
    conftest unregisters it after each test."""
    from nanometa_live.api.config_service import ConfigService, set_config_service

    service = ConfigService(config, backend=backend, source_name=source_name)
    set_config_service(service)
    return service


def holding(fn, config_index):
    """A run-control callback whose ``app-config`` argument (position
    ``config_index``) is the configuration the service holds when it is
    called: Dash's Start plans from the service (Correction C10 of plan
    4b), and a tab's copy follows the service."""
    def call(*args):
        hold_config(args[config_index])
        return fn(*args)
    return call
