"""Sample list view model for the HTTP API."""
import os
from dataclasses import dataclass
from typing import Any, List, Mapping, Optional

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


@dataclass(frozen=True)
class SampleInfo:
    """One detected sample; the API serves it as ``SampleView``."""
    name: str
    display_name: str
    has_output: bool
    negative_control: bool
    #: Reports of this sample the verdict's load could not open or parse.
    #: ``has_output`` stays true for such a sample: a file is on disk.
    unreadable_reports: int = 0


def build_sample_views(main_dir: Optional[str],
                       config: Optional[Mapping[str, Any]],
                       unreadable_by_sample: Optional[Mapping[str, int]] = None,
                       ) -> List[SampleInfo]:
    """One view per detected sample, excluding the "All Samples" aggregate.

    ``has_output`` is false for samples that offer no output on disk or that
    the manifest records as failed (``_dataless_samples``).
    ``unreadable_by_sample`` is ``VerdictResult.unreadable_by_sample`` of the
    verdict for the same directory. It is handed in and not loaded here: the
    verdict has made that load, and a second one repeats the whole parse on
    every tick whose result cannot be cached.
    """
    if not main_dir or not os.path.isdir(main_dir):
        return []
    cfg = dict(config or {})
    samples = [s for s in get_available_samples(main_dir)
               if s != "All Samples"]
    dataless = _dataless_samples(
        samples, slim_file_mapping(get_sample_file_mapping(main_dir)), cfg)
    unreadable = unreadable_by_sample or {}
    return [
        SampleInfo(
            name=s,
            display_name=display_sample_name(s),
            has_output=s not in dataless,
            negative_control=is_negative_control(s, cfg),
            unreadable_reports=unreadable.get(s, 0),
        )
        for s in samples
    ]
