"""Input checks for the Watchlist tab's Add Custom Species form.

The checks live in ``core/watchlist/add_checks.py``, where the watchlist
service uses them too; this module names them for the Dash tab.
"""

from nanometa_live.core.watchlist.add_checks import (  # noqa: F401
    custom_species_problem,
    positive_int,
)
