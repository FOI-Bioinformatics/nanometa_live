"""Sample list view model for the HTTP API."""
import os
from typing import Any, List, Mapping, Optional

from pydantic import BaseModel

from nanometa_live.app.callbacks.samples import (
    _dataless_samples,
    slim_file_mapping,
)
from nanometa_live.core.utils.attribution import is_negative_control
from nanometa_live.core.utils.sample_detector import (
    get_available_samples,
    get_sample_file_mapping,
)
from nanometa_live.core.utils.sample_labels import display_sample_name


class SampleView(BaseModel):
    name: str
    display_name: str
    has_output: bool
    negative_control: bool


def build_sample_views(main_dir: Optional[str],
                       config: Optional[Mapping[str, Any]]) -> List[SampleView]:
    """One view per detected sample, excluding the "All Samples" aggregate.

    ``has_output`` is false for samples that offer no output on disk or that
    the manifest records as failed (``_dataless_samples``).
    """
    if not main_dir or not os.path.isdir(main_dir):
        return []
    cfg = dict(config or {})
    samples = [s for s in get_available_samples(main_dir)
               if s != "All Samples"]
    dataless = _dataless_samples(
        samples, slim_file_mapping(get_sample_file_mapping(main_dir)), cfg)
    return [
        SampleView(
            name=s,
            display_name=display_sample_name(s),
            has_output=s not in dataless,
            negative_control=is_negative_control(s, cfg),
        )
        for s in samples
    ]
