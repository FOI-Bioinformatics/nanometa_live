"""Quality Control page view model.

What the Quality Control page states about one sample, or about all
samples together. The Dash tab is to render from these objects and the
HTTP API to serialise them, so the two cannot state different things.

This module holds ``QcInputs``, the measurements the page's builders read,
gathered once per request. The two quality cards are built from it in
``viewmodels/qc_cards.py``.
"""
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple


@dataclass(frozen=True)
class QcInputs:
    """The QC measurements of one selection, as the loaders returned them.

    ``fastp_payloads`` are the reduced fastp payloads of the selection
    (``load_fastp_card_payloads``), empty without fastp output.
    ``seqkit`` is the pooled SeqKit summary (``summarize_seqkit_rows``,
    which carries ``total_reads``), None when no SeqKit row was read.
    ``classified`` and ``unclassified`` are the Kraken2 counts
    (``get_classification_stats``), None when no Kraken2 report was read:
    None means not measured, never zero.
    """
    fastp_payloads: Tuple[Mapping[str, Any], ...]
    seqkit: Optional[Mapping[str, Any]]
    classified: Optional[int]
    unclassified: Optional[int]
