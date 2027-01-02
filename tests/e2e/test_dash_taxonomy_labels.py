"""Dash's Taxonomy tab places its Sankey labels by the rule of custom.js."""
import pytest

from .conftest import wait_until
from .test_v2_deployment import _open_dash
from .test_v2_taxonomy import COVERING, READ_NODES, _expected_placement

pytestmark = pytest.mark.e2e

PLOT = "#classification-plot"


def _open_taxonomy(page, server):
    _open_dash(page, server, ".tab-taxonomy", PLOT)
    wait_until(lambda: page.locator(f"{PLOT} .sankey .sankey-node").count() > 0, 60,
               "the Dash Sankey to be drawn")
    page.wait_for_timeout(1_500)        # the script's 150 ms settle and plotly's transition


def test_a_freshly_opened_taxonomy_tab_places_its_labels(live_server, page,
                                                         dataset_with_detection):
    server = live_server(dataset_with_detection, full_dash=True)
    _open_taxonomy(page, server)
    nodes = page.evaluate(READ_NODES, PLOT)
    drawn = [(n["text"], float(n["x"]), n["anchor"]) for n in nodes if n["text"]]
    assert drawn and drawn == _expected_placement(nodes)
    assert page.evaluate(COVERING, PLOT) == []


def _placed(page):
    nodes = page.evaluate(READ_NODES, PLOT)
    drawn = [(n["text"], float(n["x"]), n["anchor"]) for n in nodes if n["text"]]
    return bool(drawn) and drawn == _expected_placement(nodes)


def test_the_labels_are_placed_again_after_a_redraw(live_server, page,
                                                    dataset_with_detection):
    """A new figure (another colour scheme), and the Sankey drawn again after
    the Sunburst: each draw resets plotly's own placement."""
    server = live_server(dataset_with_detection, full_dash=True)
    _open_taxonomy(page, server)
    page.locator("#classification-color-scheme").select_option("viridis")
    page.wait_for_timeout(2_500)
    wait_until(lambda: _placed(page), 30, "the labels of the recoloured Sankey to be placed")
    page.locator("#classification-view-type").get_by_text("Ring View").click()
    wait_until(lambda: page.locator(f"{PLOT} .sunburst").count() > 0, 30, "the Sunburst")
    page.locator("#classification-view-type").get_by_text("Flow View").click()
    wait_until(lambda: page.locator(f"{PLOT} .sankey .sankey-node").count() > 0, 30,
               "the Sankey again")
    page.wait_for_timeout(1_500)
    wait_until(lambda: _placed(page), 30, "the labels of the Sankey drawn again to be placed")
    assert page.evaluate(COVERING, PLOT) == []
