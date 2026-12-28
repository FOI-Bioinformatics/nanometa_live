"""How the Configuration form draws its groups: which are advanced (Dash's
Advanced accordion, collapsed until opened), the sentence Dash draws with a
group, and the tooltip of a group's heading, in Dash's words. Dash's form
(``app/components/config_form.py``) draws them from here and the API sends
them with each group (``ConfigGroupView``), so the page decides none of them.

This module imports no web framework: the API imports it.
"""

from nanometa_live.viewmodels.configuration_fields import (
    ANALYSIS, CONFIRMATION, DISPLAY, PERFORMANCE, PIPELINE_SOURCE, PROCESSING,
    READ_FILTERING,
)

#: The groups Dash draws in its Advanced accordion, collapsed until opened.
ADVANCED_GROUPS = (PIPELINE_SOURCE, PROCESSING, READ_FILTERING, ANALYSIS,
                   DISPLAY, PERFORMANCE)

#: The sentences Dash draws with a group, and the tooltip of a group's
#: heading, in Dash's words (``app/components/config_form.py`` draws them
#: from here).
CONFIRMATION_TOOLTIP = (
    "After initial species identification, confirmation testing compares "
    "DNA sequences against known reference genomes to verify results. "
    "This reduces false positives.")
CONFIRMATION_NOTE = (
    "Reference genomes are downloaded in the Watchlist & Preparation tab, "
    "where you also enable the organisms you want to monitor.")
PIPELINE_SOURCE_NOTE = "Tip: toggle Offline mode from the switch in the header bar."
READ_FILTERING_LEAD = "For amplicon or short-read protocols: "
READ_FILTERING_NOTE = (
    "lower the length filter. The defaults below assume ONT whole-genome "
    "reads (5-50 kb). The validation identity threshold is in the "
    "Confirmation Testing section above.")
GROUP_NOTES = {CONFIRMATION: CONFIRMATION_NOTE,
               PIPELINE_SOURCE: PIPELINE_SOURCE_NOTE,
               READ_FILTERING: READ_FILTERING_LEAD + READ_FILTERING_NOTE}
GROUP_TOOLTIPS = {CONFIRMATION: CONFIRMATION_TOOLTIP}
