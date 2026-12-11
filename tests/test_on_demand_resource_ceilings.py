"""On-demand validation launches under the machine's ceilings (audit finding
32): without them BLAST and minimap2 asked for more memory than an 8 GB
laptop has, where the main run had been clamped.
"""

import pytest

from nanometa_live.core.config import parameter_mapping as pm
from tests.on_demand_rig import Rig

pytestmark = pytest.mark.unit


@pytest.fixture
def rig(tmp_path, monkeypatch):
    return Rig(tmp_path, monkeypatch)


class TestResourceCeilingsTravel:
    def test_command_carries_the_main_launch_ceilings(self, rig):
        rig.genome(263)
        rig.validate()
        expected = pm.resource_ceiling_params(rig.config)
        assert "max_memory" in expected, "the host ceiling must resolve on this machine"
        assert rig.flag("--max_cpus") == "6"
        assert rig.flag("--max_memory") == expected["max_memory"]

    def test_main_launch_sends_the_same_pair(self):
        # One resolver for both launches: the main params and the on-demand
        # command cannot disagree about the ceiling.
        ceilings = pm.resource_ceiling_params({"max_cpus": 6})
        assert ceilings["max_cpus"] == 6
        assert ceilings["max_memory"].endswith("GB")
        explicit = pm.resource_ceiling_params({"max_memory": "24.GB"})
        assert explicit == {"max_memory": "24.GB"}

    def test_no_cpu_setting_sends_no_max_cpus(self, rig):
        rig.genome(263)
        rig.config.pop("max_cpus")
        rig.validate()
        argv = rig.launch()["argv"]
        assert "--max_cpus" not in argv
        assert "--max_memory" in argv
