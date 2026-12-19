"""The Configuration form's widget list, derived from the field registry.

The Configuration tab references the same set of form widgets from four places
that historically drifted by hand (see CLAUDE.md "save / load / dirty-state
symmetry"):

1. ``apply_config_changes``        -- reads them as ``State`` for the configuration service's Apply.
2. ``initialize_form_from_config`` -- writes them as ``Output`` from the config.
3. ``detect_form_changes``         -- reads them as ``Input`` to flag "Modified" and build the autosave draft.
4. ``form_config_values``          -- keys the same values by configuration key for
   ``ConfigService.apply``, which reads them with ``parse_config_values``
   (``viewmodels/configuration_apply.py``), the one parser of an Apply.

The fields themselves are defined once, in
``nanometa_live.viewmodels.configuration_fields.FIELDS`` (plan 4b): the key,
widget, words, bounds and choices of each. This module only derives the
``(component_id, form_config_values keyword)`` pairs the Dash callbacks
bind; ``tests/test_config_field_registry.py`` asserts every consumer matches
it, so a divergence fails CI instead of shipping silently.

Every Configuration-form widget uses the component id ``"<name>-input"`` with
the Dash ``value`` property. Order follows ``FIELDS`` (the form's own order);
the set -- not the order -- is what the consumers must agree on.
"""

from nanometa_live.viewmodels.configuration_fields import FIELDS

#: Ordered ``(component_id, form_config_values keyword)`` for every
#: operator-editable Configuration-form widget.
CONFIG_FORM_FIELDS = tuple((spec.widget, spec.form_keyword) for spec in FIELDS)

#: Component ids of all Configuration-form widgets (order-independent set).
FORM_FIELD_IDS = frozenset(cid for cid, _ in CONFIG_FORM_FIELDS)

#: ``form_config_values`` keyword names for the form fields.
FORM_FIELD_KWARGS = frozenset(kw for _, kw in CONFIG_FORM_FIELDS)
