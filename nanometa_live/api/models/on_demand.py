"""The on-demand validation's answers (plan 4g, Task 9).

Every word and state is decided in ``viewmodels/on_demand.py``; these models
carry it. All of them are readable from another computer and name no path.
"""

from typing import List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.api.jobs import JobView
from nanometa_live.viewmodels.on_demand import (
    OnDemandOffer, OutcomeWords, RunRefusal)
from nanometa_live.viewmodels.validation import row_key

OnDemandMethod = Literal["blast", "minimap2", "both"]
OnDemandRefusalCode = Literal[
    "starting", "running", "orphan", "lock_unread", "import_running", "busy",
    "visualization_only", "no_pipeline", "no_reads", "invalid",
    "offline_genome", "unexpected"]


class OnDemandMethodView(BaseModel):
    """One method of validation: the value a request sends, its label and
    what it does."""
    value: OnDemandMethod
    label: str
    detail: str


class OnDemandRunningView(BaseModel):
    """The validation that runs, whichever interface started it."""
    organism: str


class OnDemandView(BaseModel):
    """Whether an organism can be validated now; ``reason`` says why not.
    For which organisms it is offered is ``can_validate`` of the Organisms
    rows, and a reason about one organism (its genome) is given when it is
    asked for. ``running`` is the validation that runs, else null.
    ``recheck``: the reason ends without an event (a validation, a bundle
    import or an analysis of another process), so the page has to ask
    again. ``note``, beside an available validation: it uses the
    confirmation settings the run was made with, and these are not the
    present ones; else null."""
    available: bool
    reason: Optional[str]
    methods: List[OnDemandMethodView]
    running: Optional[OnDemandRunningView]
    recheck: bool
    note: Optional[str]

    @classmethod
    def from_offer(cls, offer: OnDemandOffer) -> "OnDemandView":
        return cls(
            available=offer.available, reason=offer.reason,
            methods=[OnDemandMethodView(value=m.value, label=m.label,
                                        detail=m.detail)
                     for m in offer.methods],
            running=(OnDemandRunningView(organism=offer.running)
                     if offer.running else None),
            recheck=offer.recheck, note=offer.note)


class OnDemandJobStarted(BaseModel):
    """202: the validation's job, followed through ``GET /jobs/{id}``."""
    job: JobView


class OnDemandRefusal(BaseModel):
    """409 from ``POST /organisms/{taxid}/validate``: nothing was started.

    ``starting``, ``running`` and ``orphan``: an analysis, or the pipeline
    an earlier session left; ``import_running``: a bundle import; ``busy``:
    another validation; ``visualization_only``, ``no_pipeline`` and
    ``no_reads``: what this session or the run lacks; ``invalid``: a request
    that cannot be read, an organism the Organisms page of that sample does
    not offer, or a taxid that several watched organisms are counted under
    without the ``entry_id`` of one; ``offline_genome``: its reference genome is not stored
    and offline mode fetches none; ``unexpected``: an exception while
    deciding, named by its type."""
    code: OnDemandRefusalCode
    title: str
    detail: str

    @classmethod
    def from_refusal(cls, refusal: RunRefusal) -> "OnDemandRefusal":
        return cls(code=refusal.code, title=refusal.title,
                   detail=refusal.sentence)


class OnDemandResult(BaseModel):
    """What a finished validation said. ``level``: ``info`` when every check
    it states confirmed the organism, else ``warning`` (a weaker result, a
    check that failed, or no result). ``taxid`` (the one the organism's reads
    are counted under), ``sample`` and ``method`` name the result stated and
    ``result_key`` its row on the Validation page (in the Genome Coverage
    section when ``method`` is ``minimap2``); ``sample`` and ``result_key``
    are null without a result."""
    sentence: str
    level: Literal["info", "warning"]
    taxid: int
    sample: Optional[str]
    method: OnDemandMethod
    result_key: Optional[str]

    @classmethod
    def from_words(cls, taxid: int, words: OutcomeWords) -> "OnDemandResult":
        return cls(sentence=words.sentence, level=words.level, taxid=taxid,
                   sample=words.sample, method=words.method,
                   result_key=(None if words.sample is None else
                               row_key(words.sample, taxid, words.method)))
