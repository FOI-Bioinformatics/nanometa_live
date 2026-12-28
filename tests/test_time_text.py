"""The date is stated unless it is today's."""
import time

import pytest

from nanometa_live.core.utils.time_text import moment

pytestmark = pytest.mark.unit


def test_today_is_a_time_and_another_day_has_its_date():
    at = time.mktime((2026, 12, 20, 16, 40, 2, 0, 0, -1))
    assert moment(at, now=at + 60) == "16:40:02"
    assert moment(at, now=at + 86_400) == "2026-12-20 16:40:02"
