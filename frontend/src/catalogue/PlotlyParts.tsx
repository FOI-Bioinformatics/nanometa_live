// Two figures drawn by the partial plotly.js bundle (charts/plotly.ts) as
// catalogue example data: a Sankey and a Sunburst built by the Taxonomy
// view's Python builders (build_sankey, build_sunburst) and serialised as
// gather_taxonomy serialises them, which is the form the API sends (plan 3d,
// ruling 2: no title, no annotations, and no label colour of the Sankey's
// own, so its labels take the theme's text colour). The page loads plotly.js
// only when this entry is drawn.
//
// taxonomy_figures.json was recorded on 2026-11-30 with Python plotly 6.7.0
// (plotly.js 3.5.0), from the repository root, by:
//
//   import json, pandas as pd, plotly.io as pio
//   from nanometa_live.app.tabs.classification_helpers import (
//       build_sankey, build_sunburst)
//   cols = ["%", "cumul_reads", "reads", "rank", "taxid", "name", "parent_taxid"]
//   rows = [  # (cumul_reads, reads, rank, taxid, name, parent); % = cumul / 10
//     (100, 100, "U", 0, "unclassified", 0), (900, 0, "R", 1, "root", 0),
//     (880, 0, "D", 2, "Bacteria", 1),
//     (600, 0, "P", 10, "Pseudomonadota", 2), (600, 0, "C", 11, "Gammaproteobacteria", 10),
//     (600, 0, "F", 100, "Enterobacteriaceae", 11),
//     (500, 0, "G", 1000, "Escherichia", 100), (500, 500, "S", 1001, "Escherichia coli", 1000),
//     (100, 0, "G", 1100, "Klebsiella", 100), (100, 100, "S", 1101, "Klebsiella pneumoniae", 1100),
//     (280, 0, "P", 20, "Bacillota", 2), (280, 0, "C", 21, "Bacilli", 20),
//     (260, 0, "F", 200, "Bacillaceae", 21), (260, 0, "G", 2100, "Bacillus", 200),
//     (200, 200, "S", 2101, "Bacillus subtilis", 2100), (60, 60, "S", 2102, "Bacillus anthracis", 2100),
//     (20, 0, "F", 210, "Listeriaceae", 21), (20, 0, "G", 2200, "Listeria", 210),
//     (20, 20, "S", 2201, "Listeria monocytogenes", 2200),
//     (20, 0, "D", 3, "Eukaryota", 1), (20, 0, "P", 30, "Ascomycota", 3),
//     (20, 0, "C", 31, "Saccharomycetes", 30), (20, 0, "F", 300, "Saccharomycetaceae", 31),
//     (20, 0, "G", 3000, "Saccharomyces", 300), (20, 20, "S", 3001, "Saccharomyces cerevisiae", 3000)]
//   df = pd.DataFrame([[c / 10, c, r, k, t, n, p] for c, r, k, t, n, p in rows], columns=cols)
//   domains = ["Bacteria", "Archaea", "Eukaryota", "Viruses"]
//   levels = ["P", "C", "O", "F", "G", "S"]
//   watched = {2102: "Bacillus anthracis (critical)"}       # the one watched taxon
//   def api_form(build):                                    # as gather_taxonomy
//       return json.loads(pio.to_json(build.figure, engine="json"))
//   json.dump({"sankey": api_form(build_sankey(df, domains, levels, 1, 10,
//                                              protected_taxa=watched)),
//              "sunburst": api_form(build_sunburst(df, domains, levels, 1, {},
//                                                  max_taxa_per_level=10,
//                                                  protected_taxa=watched))},
//             open("frontend/src/catalogue/taxonomy_figures.json", "w"),
//             indent=1, sort_keys=True)

import { PlotlyFigure, type PlotlyFigureProps } from '../charts/PlotlyFigure'
import recorded from './taxonomy_figures.json'

type Figure = PlotlyFigureProps['figure']

const figures = recorded as unknown as { sankey: Figure; sunburst: Figure }

export function RecordedTaxonomyFigures() {
  return (
    <div data-catalogue-plotly>
      <PlotlyFigure figure={figures.sankey} title="Example Sankey figure" className="nm-cat-plotly-sankey" />
      <PlotlyFigure figure={figures.sunburst} title="Example Sunburst figure" className="nm-cat-plotly-sunburst" />
    </div>
  )
}
