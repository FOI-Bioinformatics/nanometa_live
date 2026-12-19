"""Taxonomy settings and the minimum-reads default (plan 3d, Task 3)."""
import inspect

import pytest

from nanometa_live.viewmodels import taxonomy as tx

CFG = {}
ALL_DOMAINS = ("Bacteria", "Archaea", "Eukaryota", "Viruses")


def norm(raw, config=CFG, n=2, aggregate=True):
    return tx.normalise_taxonomy_settings(raw, config=config, n_samples=n, aggregate=aggregate)


def test_presets_are_dashs():
    assert dict(tx.TAXONOMY_PRESETS) == {
        "standard": ("P", "C", "O", "F", "G", "S"),
        "overview": ("D", "K", "P", "C"),
        "species_focus": ("F", "G", "S"),
        "clinical": ("F", "G", "S"),
        "full": ("D", "K", "P", "C", "O", "F", "G", "S"),
        "subspecies_focus": ("G", "S", "S1"),
    }
    assert "custom" not in tx.TAXONOMY_PRESETS
    assert tx.CHART_LEVEL_ORDER == ("D", "K", "P", "C", "O", "F", "G", "S", "S1")


@pytest.mark.parametrize("configured,n,aggregate,expected", [
    (None, 2, True, (10, "min reads (10 default)")),
    (10, 11, True, (10, "min reads (10 default)")),
    (10, 12, True, (60, "min reads (60 recommended at 12 samples)")),
    (10, 96, True, (480, "min reads (480 recommended at 96 samples)")),
    (10, 96, False, (480, "min reads (480 recommended at 96 samples)")),
    (50, 11, True, (50, "min reads (50 default)")),
    (50, 12, True, (60, "min reads (60 recommended at 12 samples)")),
    (50, 96, True, (480, "min reads (480 recommended at 96 samples)")),
    ("junk", 3, True, (10, "min reads (10 default)")),
    (-4, 3, True, (1, "min reads (1 default)")),
])
def test_min_reads_default_follows_the_configured_floor_and_the_aggregate_rule(
        configured, n, aggregate, expected):
    cfg = {} if configured is None else {"default_reads_per_level": configured}
    value, hint = tx.min_reads_default(cfg, n, aggregate)
    if aggregate or n < 12:
        assert (value, hint) == expected
    else:
        # the hint is independent of the view; the value is the configured floor
        assert hint == expected[1]
        assert value == max(1, int(cfg.get("default_reads_per_level") or 10))


def test_every_malformed_setting_normalises_to_its_default():
    default = norm({})
    assert default == tx.TaxonomySettings(
        view="sankey", preset="standard", levels=("P", "C", "O", "F", "G", "S"),
        domains=ALL_DOMAINS, min_reads=10, max_taxa=10, color="lineage", height="auto")
    bad = {
        "view": "pie", "preset": "nope", "levels": "X", "domains": "Mars",
        "min_reads": "-3", "max_taxa": "7", "color": "neon", "height": "77",
    }
    assert norm(bad) == default
    for key, value in [("min_reads", "0"), ("min_reads", "abc"), ("min_reads", "1.5"),
                       ("min_reads", ["5", "6"]), ("min_reads", None), ("min_reads", 3.5),
                       ("max_taxa", "abc"), ("max_taxa", ["5", "10"]), ("max_taxa", ""),
                       ("view", ["sankey", "sunburst"]), ("view", 5), ("color", ["dark"]),
                       ("height", ["600"]), ("preset", ["clinical"]), ("height", None),
                       ("domains", 5), ("levels", 5), ("max_taxa", {"a": 1})]:
        assert norm({key: value}) == default, (key, value)
    # valid values are kept
    got = norm({"view": "sunburst", "preset": "clinical", "min_reads": "25", "max_taxa": "0",
                "color": "dark", "height": "1200", "domains": "Viruses,Archaea"})
    assert (got.view, got.preset, got.levels, got.min_reads, got.max_taxa, got.color,
            got.height, got.domains) == ("sunburst", "clinical", ("F", "G", "S"), 25, 0, "dark",
                                         "1200", ("Archaea", "Viruses"))
    # a default that depends on the data
    assert norm({}, config={"default_reads_per_level": 50}, n=12).min_reads == 60
    # a known preset ignores the levels parameter
    assert norm({"preset": "overview", "levels": "S,G"}).levels == ("D", "K", "P", "C")


def test_custom_with_no_levels_takes_the_configured_hierarchy():
    assert norm({"preset": "custom"}).levels == ("D", "C", "G", "S")
    cfg = {"default_hierarchy_letters": ["S", "G", "Q", "P"]}
    assert norm({"preset": "custom"}, config=cfg).levels == ("P", "G", "S")
    assert norm({"preset": "custom", "levels": "X,Y"}, config=cfg).levels == ("P", "G", "S")
    assert norm({"preset": "custom"}, config={"default_hierarchy_letters": "bad"}).levels == ("D", "C", "G", "S")


def test_levels_are_ordered_broadest_first():
    assert norm({"preset": "custom", "levels": "S,G,D,S1"}).levels == ("D", "G", "S", "S1")
    assert norm({"preset": "custom", "levels": ["S", "P", "bogus"]}).levels == ("P", "S")
    assert norm({"preset": "custom", "levels": ["S,F", "D"]}).levels == ("D", "F", "S")


def test_no_domain_means_all_four():
    assert norm({"domains": ""}).domains == ALL_DOMAINS
    assert norm({"domains": []}).domains == ALL_DOMAINS
    assert norm({"domains": "Viruses,Bacteria"}).domains == ("Bacteria", "Viruses")
    assert norm({"domains": ["Eukaryota", "Eukaryota"]}).domains == ("Eukaryota",)


def test_the_view_model_imports_no_web_framework():
    import ast
    tree = ast.parse(inspect.getsource(tx))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0])
    assert not names & {"pydantic", "fastapi"}


def test_dash_callbacks_use_the_view_model(monkeypatch):
    from dash import Dash, no_update
    from nanometa_live.app.tabs import classification_tab
    from tests.dash_test_utils import get_callback_fn

    app = Dash(__name__, suppress_callback_exceptions=True)
    classification_tab.register_classification_callbacks(app)
    preset_fn = get_callback_fn(app, "classification-levels-input.value")
    scale_fn = get_callback_fn(app, "classification-filter-input.value")

    assert preset_fn("custom") is no_update
    for preset, levels in tx.TAXONOMY_PRESETS.items():
        assert preset_fn(preset) == list(levels)
    assert preset_fn("nonsense") == list(tx.TAXONOMY_PRESETS["standard"])

    samples = [f"b{i}" for i in range(14)]
    cfg = {"default_reads_per_level": 10}
    value, hint, _ = scale_fn(samples, "All Samples", 10, cfg)
    assert (value, hint) == tx.min_reads_default(cfg, 14, True)

    monkeypatch.setattr(tx, "min_reads_default", lambda c, n, a: (777, "sentinel"))
    value, hint, _ = scale_fn(samples, "All Samples", 10, cfg)
    assert (value, hint) == (777, "sentinel")
    monkeypatch.setattr(tx, "TAXONOMY_PRESETS", {"standard": ("D",)})
    assert preset_fn("standard") == ["D"]


def test_an_over_long_number_is_malformed_not_an_error():
    default = norm({})
    assert norm({"min_reads": "9" * 5000}) == default
    assert norm({"max_taxa": "9" * 5000}) == default
    assert norm({"min_reads": "9" * 10}) == default
    assert norm({"min_reads": "999999999"}).min_reads == 999999999


@pytest.mark.parametrize("configured", [float("inf"), float("-inf"), 1e308,
                                        float("nan")])
def test_min_reads_default_survives_an_unrepresentable_configured_floor(configured):
    """A configuration of ``default_reads_per_level: .inf`` made ``int()``
    raise OverflowError, which the normaliser passed on: both Taxonomy routes
    answered 500 and the Dash callbacks raised (Task 5 review)."""
    cfg = {"default_reads_per_level": configured}
    value, hint = tx.min_reads_default(cfg, 14, True)
    assert isinstance(value, int) and value >= 1 and hint
    settings = tx.normalise_taxonomy_settings({}, config=cfg, n_samples=14,
                                              aggregate=True)
    assert settings.min_reads == value
