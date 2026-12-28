"""The Taxonomy page response.

Mirrors ``viewmodels.taxonomy.TaxonomyView`` field for field. The settings
are the ones applied (``normalise_taxonomy_settings``), never the query's
text, and each is typed by the choices the page offers. The figure is
plotly's JSON for the Sankey or Sunburst, without title and annotations, as
an untyped JSON object; the caption, legend and notes travel beside it.
"""

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel

from nanometa_live.viewmodels.taxonomy import TaxonomyView

TaxonomyState = Literal["ok", "no_results", "no_output", "not_measured",
                        "error"]
TaxonomyChart = Literal["sankey", "sunburst"]
TaxonomyPreset = Literal["standard", "overview", "species_focus", "clinical",
                         "full", "subspecies_focus", "custom"]
TaxonomyLevel = Literal["D", "K", "P", "C", "O", "F", "G", "S", "S1"]
TaxonomyDomain = Literal["Bacteria", "Archaea", "Eukaryota", "Viruses"]
TaxonomyMaxTaxa = Literal[5, 10, 15, 20, 30, 50, 0]
TaxonomyColor = Literal["lineage", "viridis", "tableau", "dark"]
TaxonomyHeight = Literal["auto", "600", "800", "1000", "1200", "1500",
                         "2000"]


class TaxonomySettingsView(BaseModel):
    """The settings the view was built with. ``max_taxa`` 0 means no cap;
    ``levels`` are ordered broadest first; ``min_reads`` is at least 1."""
    view: TaxonomyChart
    preset: TaxonomyPreset
    levels: List[TaxonomyLevel]
    domains: List[TaxonomyDomain]
    min_reads: int
    max_taxa: TaxonomyMaxTaxa
    color: TaxonomyColor
    height: TaxonomyHeight


class TaxonomyLegendItemView(BaseModel):
    """One legend entry: a swatch of ``color`` and its label; ``watched``
    marks the entry that explains the watched taxa's colour."""
    label: str
    color: str
    watched: bool


class TaxonomyViewModel(BaseModel):
    """The Taxonomy page of one sample or of all samples together.

    ``state`` is "ok" or the reason nothing is drawn, which ``message``
    states. In "ok" ``figure`` may be null: ``empty_text`` then says why
    (no classified read, or filters that leave nothing). ``presets`` maps
    each preset to its levels; ``notes`` state what the chart leaves out.
    """
    state: TaxonomyState
    message: str
    sample: str
    settings: TaxonomySettingsView
    presets: Dict[str, List[TaxonomyLevel]]
    min_reads_hint: str
    figure: Optional[Dict[str, Any]]
    empty_text: Optional[str]
    caption: str
    legend_title: str
    legend: List[TaxonomyLegendItemView]
    notes: List[str]
    node_count: int

    @classmethod
    def from_view(cls, v: TaxonomyView) -> "TaxonomyViewModel":
        # Built field by field: ``dataclasses.asdict`` would deep-copy the
        # figure, which at 3,100 taxa is most of the response.
        s = v.settings
        return cls(
            state=v.state, message=v.message, sample=v.sample,
            settings=TaxonomySettingsView(
                view=s.view, preset=s.preset, levels=list(s.levels),
                domains=list(s.domains), min_reads=s.min_reads,
                max_taxa=s.max_taxa, color=s.color, height=s.height),
            presets={k: list(levels) for k, levels in v.presets.items()},
            min_reads_hint=v.min_reads_hint, figure=v.figure,
            empty_text=v.empty_text, caption=v.caption,
            legend_title=v.legend_title,
            legend=[TaxonomyLegendItemView(label=i.label, color=i.color,
                                           watched=i.watched)
                    for i in v.legend],
            notes=list(v.notes), node_count=v.node_count)


class TaxonomyResponse(BaseModel):
    epoch: int
    results_dir: str
    view: TaxonomyViewModel

    @classmethod
    def from_view(cls, epoch: int, results_dir: str,
                  view: TaxonomyView) -> "TaxonomyResponse":
        return cls(epoch=epoch, results_dir=results_dir,
                   view=TaxonomyViewModel.from_view(view))
