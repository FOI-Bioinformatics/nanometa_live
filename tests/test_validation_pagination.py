"""Tests for the validation tab's card-list pagination (the grouped coverage
selector is the coverage section's since plan 3f Task 8).

Closes P1-T06 and P1-T07 from
docs/audit-2026-04-28-throughput-ux.md.
"""

from dash import html

from nanometa_live.app.tabs.validation_tab_helpers import (
    _CARD_LIST_INITIAL_LIMIT,
    _build_paginated_card_list,
)


# ---------------------------------------------------------------- pagination


class TestPaginatedCardList:
    """The paginated wrapper must cap initial DOM at 30 cards but
    surface a "Show all" button so the operator can request the full set."""

    def _make_cards(self, n: int):
        return [html.Div(f"card-{i}") for i in range(n)]

    def test_short_list_renders_in_full(self):
        cards = self._make_cards(5)
        result = _build_paginated_card_list(cards, show_all=False,
                                            show_all_button_id="b")
        # 5 cards + no footer
        assert len(result.children) == 5

    def test_long_list_renders_first_page_plus_footer(self):
        cards = self._make_cards(120)
        result = _build_paginated_card_list(cards, show_all=False,
                                            show_all_button_id="blast-show-all-btn")
        # 30 cards + 1 footer Div
        assert len(result.children) == _CARD_LIST_INITIAL_LIMIT + 1
        footer = result.children[-1]
        # Footer text mentions both visible and total counts
        rendered = str(footer.to_plotly_json())
        assert f"Showing {_CARD_LIST_INITIAL_LIMIT} of 120" in rendered
        assert "Show all 120" in rendered

    def test_show_all_renders_every_card(self):
        cards = self._make_cards(120)
        result = _build_paginated_card_list(cards, show_all=True,
                                            show_all_button_id="b")
        # 120 cards + 1 footer noting "Showing all"
        assert len(result.children) == 121

    def test_empty_list_returns_empty_div(self):
        result = _build_paginated_card_list([], show_all=False,
                                            show_all_button_id="b")
        assert result.children == []
