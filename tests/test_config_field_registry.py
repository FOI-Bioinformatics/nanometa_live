"""Guard: the Configuration-form field set stays in lock-step everywhere.

The Configuration tab maintained the same field set by hand in four places
(apply_config_changes States, initialize_form_from_config Outputs,
detect_form_changes Inputs, form_config_values kwargs). Drift between them
silently mis-reports the form or launches a stale config. These tests assert all
four derive from the single CONFIG_FORM_FIELDS registry, so adding a field to one
consumer but not the registry (or vice versa) fails CI instead of shipping.
"""

import inspect
import re
from unittest.mock import MagicMock

from unittest.mock import patch

import pytest

from dash_test_utils import make_callback_app, get_callback_fn
from nanometa_live.app.tabs.config_tab import register_config_callbacks
from nanometa_live.app.tabs.config_tab_helpers import form_config_values
from nanometa_live.app.tabs.config_field_registry import (
    CONFIG_FORM_FIELDS,
    FORM_FIELD_IDS,
    FORM_FIELD_KWARGS,
)


@pytest.fixture
def config_app():
    # register_config_callbacks needs a BackendManager; a mock is fine here --
    # we only introspect the registered callbacks' Input/Output/State sets.
    return make_callback_app(lambda app: register_config_callbacks(app, MagicMock()))


def _form_ids(items):
    """Form-widget component ids ("<name>-input") from a spec inputs/state list."""
    out = set()
    for s in items:
        cid = s.get("id") if isinstance(s, dict) else getattr(s, "component_id", None)
        if cid and str(cid).endswith("-input"):
            out.add(str(cid))
    return out


def _find_callback(app, *, key_contains, exclude=()):
    """Return the (cb_id, spec) whose callback_map key contains all of
    ``key_contains`` and none of ``exclude``."""
    for cb_id, spec in app.callback_map.items():
        if all(k in cb_id for k in key_contains) and not any(x in cb_id for x in exclude):
            return cb_id, spec
    raise AssertionError(f"no callback matching {key_contains!r}")


def test_apply_states_match_registry(config_app):
    _cb, spec = _find_callback(config_app, key_contains=["apply-config-button.children"])
    assert _form_ids(spec["state"]) == FORM_FIELD_IDS


def test_detect_inputs_match_registry(config_app):
    _cb, spec = _find_callback(
        config_app, key_contains=["config-form-draft.data", "config-modified.data"]
    )
    assert _form_ids(spec["inputs"]) == FORM_FIELD_IDS


def test_initialize_outputs_match_registry(config_app):
    # initialize_form_from_config's Outputs are encoded in the callback_map key.
    cb_id, _spec = _find_callback(
        config_app, key_contains=["config-form-initialized.data", "analysis-name-input.value"]
    )
    out_ids = set(re.findall(r"([a-z0-9-]+-input)\.value", cb_id))
    assert out_ids == FORM_FIELD_IDS


def test_form_config_values_kwargs_match_registry():
    params = inspect.signature(form_config_values).parameters
    kw_only = {
        name for name, p in params.items()
        if p.kind == inspect.Parameter.KEYWORD_ONLY
    }
    assert kw_only == FORM_FIELD_KWARGS


def test_apply_maps_each_state_value_to_its_keyword(config_app):
    """apply_config_changes receives form values positionally (States are
    generated from the registry) and zips them to form_config_values keywords
    by _FORM_KWARGS. Drive it with a distinct value per field and assert each
    keyword received the value of its OWN field -- i.e. the positional zip did
    not shift the mapping. form_config_values and the configuration service
    are mocked to isolate the callback's value->keyword wiring from path/range
    validation."""
    from types import SimpleNamespace
    # apply is the only callback that writes config-feedback-alert.is_open.
    fn = get_callback_fn(config_app, "config-feedback-alert")

    # One distinct value per field, in registry (State) order.
    values = [f"val::{kw}" for _, kw in CONFIG_FORM_FIELDS]
    captured = {}

    def fake_values(**kwargs):
        captured.update(kwargs)
        return {}

    service = MagicMock()
    service.apply.return_value = SimpleNamespace(
        ok=False, stale=False, notice=None,
        refusal=SimpleNamespace(title="t", message="m", level="danger"))
    with patch("nanometa_live.app.tabs.config_tab.form_config_values",
               side_effect=fake_values), \
         patch("nanometa_live.app.tabs.config_tab.config_service",
               return_value=service):
        # the Apply request, then the form values, then the tab's
        # config-version, the draft and the form-refresh trigger (the last
        # three States).
        fn({"n": 1}, *values, {"version": "v"}, None, False)

    # Every keyword got exactly its own field's value (no off-by-one shift).
    for _, kw in CONFIG_FORM_FIELDS:
        assert captured.get(kw) == f"val::{kw}", f"keyword {kw} got {captured.get(kw)!r}"
    assert set(captured) == FORM_FIELD_KWARGS


# --------------------------------------------------------------------------- #
# The field registry of plan 4b: Dash's form draws its words from it
# --------------------------------------------------------------------------- #

def _walk(node, ancestors=()):
    if node is None or isinstance(node, (str, int, float)):
        return
    yield node, ancestors
    kids = getattr(node, "children", None)
    for child in (kids if isinstance(kids, (list, tuple)) else [kids]):
        yield from _walk(child, ancestors + (node,))


def _texts(node):
    if node is None:
        return []
    if isinstance(node, (str, int, float)):
        return [str(node)] if str(node) != "" else []
    if isinstance(node, (list, tuple)):
        return [t for child in node for t in _texts(child)]
    return _texts(getattr(node, "children", None))


def test_config_form_fields_are_derived_from_the_registry():
    from nanometa_live.viewmodels.configuration_fields import FIELDS
    assert CONFIG_FORM_FIELDS == tuple((f.widget, f.form_keyword) for f in FIELDS)


def test_the_dash_form_draws_the_registrys_words_and_bounds():
    """Each widget of create_config_form carries the registry's label, help,
    tooltip, bounds, choices, placeholder and default: one definition."""
    import dash_bootstrap_components as dbc
    from dash import html
    from nanometa_live.app.components.config_form import create_config_form
    from nanometa_live.viewmodels.configuration_fields import FIELDS

    form = create_config_form()
    nodes = list(_walk(form))
    for spec in FIELDS:
        widget, ancestors = next((n, a) for n, a in nodes
                                 if getattr(n, "id", None) == spec.widget)
        col = next(a for a in reversed(ancestors) if isinstance(a, dbc.Col))
        inside = [n for n, _ in _walk(col)]
        labels = [n for n in inside if isinstance(n, dbc.Label)
                  and getattr(n, "html_for", None) == spec.widget]
        if spec.kind == "switch":
            assert widget.label == spec.label, spec.widget
        else:
            kids = labels[0].children
            kids = kids if isinstance(kids, list) else [kids]
            # A label whose words follow the form (the pipeline location's,
            # CFG-65) holds them in a span "<widget>-label".
            kids = [k.children if isinstance(k, html.Span)
                    and str(getattr(k, "id", "")).endswith("-label") else k
                    for k in kids]
            assert "".join(k for k in kids if isinstance(k, str)).strip() == spec.label
        helps = [n for n in inside if isinstance(n, dbc.FormText)]
        assert ("".join(_texts(helps[0])) if helps else None) == spec.help, spec.widget
        tips = [" ".join(_texts(n)) for n in inside if isinstance(n, dbc.Tooltip)]
        assert (tips[0] if tips else None) == spec.tooltip, spec.widget
        badges = [" ".join(_texts(n)) for n in inside if isinstance(n, dbc.Badge)]
        assert (badges[0] if badges else None) == spec.badge, spec.widget
        assert any(isinstance(n, html.Span) and _texts(n) == ["*"]
                   for n in inside) == spec.required, spec.widget
        assert getattr(widget, "placeholder", None) == spec.placeholder, spec.widget
        assert getattr(widget, "min", None) == spec.minimum, spec.widget
        assert getattr(widget, "max", None) == spec.maximum, spec.widget
        if spec.kind in ("integer", "integer_or_empty", "decimal"):
            assert widget.step == (spec.step if spec.step is not None else "any")
        options = getattr(widget, "options", None)
        if spec.choices and spec.key != "pipeline_branch":
            assert [(o["value"], o["label"]) for o in options] == list(spec.choices)
        if spec.kind not in ("source", "path", "multi") and spec.key != "max_cpus" \
                and spec.default is not None and spec.key != "analysis_name":
            assert widget.value == spec.default, spec.widget


def test_the_mode_aware_helps_come_from_the_registry(config_app):
    from nanometa_live.viewmodels.configuration_fields import FIELD_BY_KEY, MODE_STATES
    fn = get_callback_fn(config_app, "kraken2-incremental-help.children")
    _value, _dis, inc_help, _cdis, chunk_help = fn("realtime", False)
    assert inc_help == MODE_STATES[("kraken2_enable_incremental", "realtime")][2]
    assert chunk_help == MODE_STATES[("batch_chunking", "realtime")][2]
    _value, _dis, inc_help, _cdis, chunk_help = fn("batch", False)
    assert inc_help == FIELD_BY_KEY["kraken2_enable_incremental"].help
    assert chunk_help == FIELD_BY_KEY["batch_chunking"].help
