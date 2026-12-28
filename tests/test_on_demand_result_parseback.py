"""On-demand validation must find the results its own run produced, and must
not shrink the main run's.

Two defects from the 2026-08-18 release check:

1. The Organisms tab's aggregate-scope token was used as a literal sample
   name, so a successful validation of a multiplexed run was reported as
   having no result. The engine now answers with every sample
   (``test_on_demand_run.py::test_the_outcome_holds_every_samples_published_result``)
   and the token is dropped where the sample in view is chosen.

2. The pipeline rebuilds ``validation/validation_results.json`` over the
   taxids it is handed, so the first on-demand call shrank the aggregate to
   its single taxid, silently dropping every main-run validation from the
   exported raw file. Since 2026-12-13 a launch names one organism and hands
   a copy of the aggregate, whose other organisms nanometanf carries over
   (``test_on_demand_run.py::test_the_other_organisms_stay_in_the_aggregate``).
"""


import pytest

from nanometa_live.core.workflow.on_demand_helpers import _normalise_sample_filter

pytestmark = pytest.mark.unit


class TestNormaliseSampleFilter:
    @pytest.mark.parametrize("token", ["all", "All", "ALL", "All Samples",
                                       "all samples", "", None])
    def test_aggregate_tokens_mean_no_filter(self, token):
        assert _normalise_sample_filter(token) is None

    def test_real_sample_name_passes_through(self):
        assert _normalise_sample_filter("barcode11") == "barcode11"


