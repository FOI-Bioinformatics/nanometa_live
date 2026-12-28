"""The Taxonomy chart as one standalone HTML file (plan 4c, D6).

The file holds the figure the page draws (the view's figure with Dash's
title, caption, legend and label colour put back, ``decorate_figure``) and
a local copy of plotly.js inline, so it opens offline and makes no request.
"""

import re
from datetime import datetime
from typing import Optional

import plotly.io as pio

from nanometa_live.app.tabs.taxonomy_render import decorate_figure

#: The sentence of a refusal when no local plotly.js can be inlined.
NO_LOCAL_PLOTLY = ("No local copy of plotly.js was found, so a chart file "
                   "that opens offline cannot be made.")
#: The file name's sample part for all samples, and for a name with nothing
#: safe left.
ALL_SAMPLES_PART = "all_samples"
SAMPLE_PART = "sample"

_UNSAFE_NAME = re.compile(r"[^A-Za-z0-9._ \-]")
_NAME_MAX = 100


def standalone_taxonomy_html(view, *, plotly_js: str) -> str:
    """The decorated figure of ``view`` as a full HTML page with
    ``plotly_js`` inlined in one script element."""
    html = pio.to_html(decorate_figure(view), full_html=True,
                       include_plotlyjs=False, include_mathjax=False)
    script = "<script type=\"text/javascript\">" + plotly_js + "</script>"
    # The library goes in the head, before the script that draws.
    return html.replace("</head>", script + "</head>", 1)


def taxonomy_export_name(view, sample: Optional[str], now: datetime) -> str:
    """``taxonomy_<view>_<sample>_<YYYYmmdd_HHMMSS>.html``: the sample part
    is ``all_samples`` for all samples; only letters, digits, dot,
    underscore, hyphen and space of a name are kept, as it goes into a
    header."""
    kept = _UNSAFE_NAME.sub("", sample or "")[:_NAME_MAX].strip(" .")
    part = (kept or SAMPLE_PART) if sample else ALL_SAMPLES_PART
    return (f"taxonomy_{view.settings.view}_{part}_"
            f"{now.strftime('%Y%m%d_%H%M%S')}.html")
