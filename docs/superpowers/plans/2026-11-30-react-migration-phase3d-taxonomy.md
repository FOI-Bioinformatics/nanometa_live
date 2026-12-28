# React Migration Phase 3d (Taxonomy) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serve a read-only Taxonomy page at `/v2/taxonomy` that reaches parity with the read-only parts of the Dash Taxonomy tab (the Sankey and Sunburst views, their controls, caption, legend, watched-organism marking, empty and error states, and the help section), with every figure, count and sentence decided once in Python and rendered by both interfaces.

**Architecture:** As plans 3a to 3c. The decisions now in `update_classification_plot`, `scale_min_reads_default`, `update_levels_from_preset` and `_watched_taxa` (`app/tabs/classification_tab.py`) move into `nanometa_live/viewmodels/taxonomy.py`. The figure builders in `app/tabs/classification_helpers.py` stay where they are, but return the figure without its title and annotations, together with the caption and legend as data. The view is memoised per (results folder, epoch, sample, settings, watched set). Dash and the API both render that view. React draws the figure JSON with a plotly.js partial bundle (core, sankey, sunburst) inside the lazily loaded Taxonomy route.

**Tech Stack:** As plan 3a, plus `plotly.js` 3.5.0 (exact pin) as a frontend dependency, imported only by the Taxonomy route. No new Python dependency.

**Spec:** `docs/superpowers/specs/2026-11-26-react-migration.md`. The relevant sections are "Goals and working targets", "Target architecture", "Technology choices" (where the spec says "a plotly.js partial bundle behind an in-house wrapper, with figures built in Python at first"), the Phase 3 row of "API and event contract", "Phases and gates" and "Invariants". Decision records 0011 to 0013 also apply.

Other sources:
- Survey: `docs/parity/inventory-2026-11-28-other-tabs.md`, section A, cited as INV-A. It is research, not a requirement. Where it and the code differ, the code is right.
- Pattern and lessons: plans 3a to 3c and their notes (`docs/audit/react-*-phase3*-2026-11-2*.md`), and CLAUDE.md, sections "API and state hub" and "Taxonomy charts share one selection rule".
- The developer guide's "Adding a data page" section is binding.

**Preconditions:**

- **Branch:** work runs on a new local branch `feat/react-migration-phase3d` created from `feat/react-migration-phase1` at 40fe72f or later. Nothing is pushed and no pull request is opened. Never commit to `dev`.
- **Commands:**
  - Python tests: `/Users/andreassjodin/miniforge3/envs/nf-core/bin/python -m pytest -q -p no:cacheprovider --basetemp=/tmp/nm-pytest-tmp`. Add `-o addopts=""` when running named files. Use a task-specific basetemp (`/tmp/nm-pytest-t<N>`) and delete it at the end of the task.
  - Frontend: `npm --prefix frontend run <script>`. Never run vitest from the repository root.
  - Browser tests: `NANOMETA_E2E=1` on `tests/e2e/`.
- **Binding lessons of 3a to 3c**, carried on every dispatch:
  - A test is written and shown failing before its code.
  - A test of behaviour that already holds is shown failing by a deliberate break, then reverted.
  - A file listing or manifest never gates a load.
  - An in-suite timing test asserts a work bound. A wall-clock budget goes in a serial script under `scripts/perf/`, because pytest-xdist triples the wall and CPU time of a few-millisecond request on this machine.
  - A test tree of 96 samples restores the loader cache capacity it raised.
  - Recorded oracles replace live comparisons before the code they compare against is removed.
  - Every task that changes a `/v2` page re-runs the browser tests for it.

## Rulings on the spec

1. **The figures are built in Python and served as plotly figure JSON.** This is the spec's own "figures built in Python at first", and INV-A section 9 recommends it. The builders are already pure, and the Sankey's node positions are computed in Python (`_calculate_hierarchical_y_positions`). Re-implementing them in TypeScript would be the largest rewrite of the migration.
   - Consequence: a change of view, levels, domains, minimum reads, cap, colour or height is a request to the server. The spec's "Local interaction: under 100 ms ... with no server round trip" is therefore not met on this page.
   - This plan budgets 300 ms from a control change to the redrawn chart at 96 samples and 3,100 taxa with the default cap, and records the result. Revisiting a setting is served from the memo and from the browser's query cache.
   - Shipping the taxon tree and filtering in the browser is the alternative. It needs the selection rule in TypeScript with a case file, and is an owner question (Open questions 1).
2. **The figure is sent without its title and annotations.** The caption, the legend and the notes are fields of the view, rendered by each interface: Dash puts them back into the figure exactly as today, and React draws them as text beside the chart.
   - Why: the caption is a sentence about the data, which the "words are decided once in Python" rule requires to be data, not HTML inside a figure.
   - Why: the title's and legend's light-theme hex colours (`#1F2937`, `#4B5563`, `#6B7280`) are unreadable in React's dark theme.
   - React overrides only the figure's paper and plot background (transparent) and the layout font colour (the theme's text token) at render time. It changes no trace.
3. **plotly.js is pinned to 3.5.0**, the plotly.js bundled by the Python plotly (6.7.0) that builds the figures. npm's current release is 4.3.1. A figure validated by Python's 3.5 schema is drawn by the same version, and Dash's `dcc.Graph` draws the same JSON. `tests/test_plotly_versions_agree.py` fails when the frontend lock file's plotly.js version differs from the version in Python plotly's `package_data/plotly.min.js` header.
4. **The lineage palette is one definition and is not changed.** `LINEAGE_PALETTE` is a categorical encoding, validated for colour-vision deficiency, and contains a green hue (`#008300`). React's "green only for an earned ALL CLEAR" rule governs states, not a categorical lineage hue. Red stays reserved for watched organisms (`WATCHED_COLOR`) in both interfaces. Whether the green hue should be replaced is an owner question (Open questions 2).
5. **The Export button and its dialog are left out until Phase 4**, because they write an HTML file on the server. plotly's own "download plot" button stays in React, with the image options Dash's graph uses. It writes nothing on the server.
6. **No change to the Dash render-memo pattern.** `update_classification_plot` calls `mark_rendered` before the result reaches the browser, the pre-existing lost-render finding of plan 3c. It is owner question 6 of 3c and stays out of this plan; the note lists the Taxonomy tab among the callbacks it affects.

## Global Constraints

### Server side

- **API.** The API is read-only, under `/api/v1`, and changes only by addition.
  - New routes: `GET /taxonomy` (All Samples) and `GET /samples/{sample}/taxonomy`. Both take the query parameters `view`, `preset`, `levels`, `domains`, `min_reads`, `max_taxa`, `color` and `height` as text.
  - No new event type, and no new field on an existing model.
- **Settings are normalised in Python and never refused.** `normalise_taxonomy_settings` maps every unknown, malformed or out-of-range value to its default and returns the applied settings with the view. Examples: `max_taxa=7`, `levels=X`, `min_reads=-3`, `view=pie`, a repeated parameter.
  - A hand-edited URL is never HTTP 422 or 500.
  - Defaults are Dash's:
    - view: `sankey`
    - preset: `standard`, which gives the levels `P, C, O, F, G, S`
    - domains: all four (`Bacteria`, `Archaea`, `Eukaryota`, `Viruses`); none selected means all four
    - max taxa: 10 (offered: 5, 10, 15, 20, 30, 50 and 0 for all)
    - colour: `lineage` (offered, in the layout's order: `lineage`, `viridis`, `tableau`, `dark`)
    - height: `auto` (offered: `auto`, `600`, `800`, `1000`, `1200`, `1500`, `2000`)
    - min reads: from `min_reads_default`
  - A level list is ordered by `CHART_LEVEL_ORDER`.
  - An empty level list under `custom` takes the configuration's `default_hierarchy_letters` filtered to the offered levels, as the Dash callback does.
- **Page data is computed in the request thread** from the loader caches. Nothing is added to `StateHub.tick`; a quiet tick stays one `check_data_freshness` call and no report parse (`tests/test_state_hub.py`).
- **Sample names from URLs.** A sample name is used only after it is found in the hub's current sample list. Otherwise the answer is HTTP 404 with a sentence, and no loader is called.
- **No endpoint answers HTTP 500 for a state its view can describe.**
  - The view states are `ok | no_results | no_output | not_measured | error`, as `OrganismsView`, each with words from Python.
  - They cover a missing results folder, a sample without output, a sample not measured, a load whose filters leave nothing to draw (state `ok`, figure null, message from Python) and a loader or builder failure.
  - The state follows plan 3a's rule: always load. The state is `no_output` only when nothing loaded, `has_output` is false and `sample_has_report_file` finds no report.
- **One memo, `taxonomy._view_memo`.**
  - Key: results folder realpath, loader freshness epoch, sample, applied settings, the watched-taxa signature (`WatchlistManager.watchlist_signature()`), the `kraken_db` path and the database profile flags.
  - Rules: epoch 0 bypasses the memo. At most 32 entries, least recently used evicted first. One lock per key, so a hit never waits behind another key's build. A view in the `error` state is not kept.
  - It is wired into `clear_all_loader_caches` and `scripts/perf/instrument.reset_caches`, and named in `tests/test_cache_inventory.py`.
- **Dash callbacks.** No per-tick loader work is added to a Dash callback. `update_classification_plot` keeps its `interval_tick_is_redundant` gate and its tab gating; `tests/test_tab_gating.py` passes unedited.
- **Imports.** `viewmodels/` imports neither pydantic nor fastapi. The response models are in `api/models/taxonomy.py`. The Dash app still starts without fastapi, uvicorn, a2wsgi and pydantic (`tests/test_server_composition.py`).
- **The figure in the API.** The figure is a JSON object, `plotly.io.to_json(fig, engine="json")` parsed back. It has no title and no annotations; the view's `caption`, `legend` and `notes` carry them. Its node and sector colours are those of the builders.
- **Selection and counting rules.** The existing taxonomy-chart rules hold unchanged and are pinned by `tests/test_taxonomy_charts_structure.py`, `tests/test_sankey_build.py`, `tests/test_sunburst_tax_levels.py` and `tests/test_taxonomy_chart_proportions.py`, which pass unedited:
  - nearest displayed ancestor;
  - watched taxa and their ancestors exempt from the cap and the minimum-reads filter;
  - a watched Sankey node filled with `WATCHED_COLOR`;
  - authoritative parents from `inspect.txt`;
  - reads counted from root plus unclassified;
  - S1 off by default.
- **Test edits.** Every existing test passes without edits unless a task names the edit.
  - Named edits: `tests/test_taxonomy_watched_taxa.py` imports `watched_taxa` from its new module, and tests that read the figure's title or annotations move to the Dash renderer.
  - The coverage floor, the code-size gate and the per-poll gate with the CI arguments are not relaxed. The code-size gate fails on functions over 80 lines and files over 800 lines outside `scripts/code_size_baseline.json`; a baselined function may shrink, never grow. The per-poll gate runs `python -m scripts.perf.scaling_bench --n 1,6,24 --scenarios quiet,incremental --layouts batch,realtime_incremental --no-figures --repeat 1 --check`.
  - No back-compatibility aliases: a moved name's importers and tests change in the same commit.

### Corrections to the current interface

Each is a statement Dash makes today that is not what it measures. Each becomes a checklist row marked as a correction, and Dash takes it too unless marked React only.

- **C1.** Every cause of an empty chart renders one message, "No Classification Data Yet ... Check that a sample is selected and the pipeline is running.": no results folder, a sample without output, a report not yet readable, and a sample whose reads are all unclassified. Each cause becomes its view state with its own words.
- **C2.** A report that could not be read (`unreadable_reports_of(frame)`) is not mentioned, so the chart's read count silently leaves it out. The view's notes carry `unreadable_reports_clause`, the verdict's sentence.
- **C3.** A loader or builder exception is drawn as the chart's only label ("Error: ...") and logged at ERROR on every render. It becomes the `error` state, logged once per message.
- **C4.** A failure to match watched organisms (`_watched_taxa` returns `{}` on any exception) is silent, so a watched organism can fall under the cap or the minimum-reads floor with nothing said. The view's notes state that the watched marking is unavailable and why.
- **C5, conditional.** Watched labels may be looked up by a raw report taxid. `_watched_taxa` looks a row's label up by `by_ncbi.get(row["taxid"])`, a report taxid used as an NCBI taxid. Task 4 tests first whether, on a database whose taxids are not NCBI's, a row can then be labelled with another entry's name and threat level.
  - If the test fails, the fallback is gated on `taxids_are_ncbi` (plan 3b's rule) and the row is a correction.
  - If it passes, the row records that the rule held.
- **C6, React only.** Dash's controls can show something other than what was drawn: an empty level or domain box draws defaults, and an auto-scaled minimum is drawn while the box may lag. React shows the applied settings the response states.

### Frontend

- **Files.** New code goes under `frontend/src/taxonomy/`, a lazily loaded route `/taxonomy`, with a navigation link replacing the disabled entry. A new wrapper `frontend/src/charts/PlotlyFigure.tsx` and `frontend/src/charts/plotly.ts` hold the partial bundle; `plotly.ts` imports `plotly.js/lib/core`, `plotly.js/lib/sankey` and `plotly.js/lib/sunburst` and nothing else.
- **Bundle budgets.** The initial bundle stays within 250 kB JavaScript and 60 kB CSS gzip; plotly.js is reachable only from the Taxonomy route. `npm run size` is extended to check each lazy route chunk against a budget:
  - QC: 20 kB, the existing unenforced budget.
  - Taxonomy: set in Task 2 at the measured gzip size of the route chunk plus its plotly chunk, rounded up to the next 25 kB, and written into the script.
- **CSP.** The `/v2` content security policy is unchanged: no `'unsafe-eval'` and no new source. A plotly.js bundle that needs either is a blocker reported to the controller, never a policy change.
- **No decision logic in components.** The state-literal fence holds.
  - Fixed vocabulary, meaning control labels and the help section, lives in `frontend/src/taxonomy/words.ts`, each entry under a `// dash: <file>` citation. The file is added to `WORDS_FILES` in `tests/test_frontend_words_match_dash.py`.
  - Presets, the applied settings, the minimum-reads hint, the caption, the legend and the notes come from the response.
- **What the browser computes:** only writing the settings into the URL, and checking the minimum-reads input before Apply (a positive integer; the spec's invariant "a number is validated before Apply"). There is no new browser rule and no new case file.
- **Design rules as 3a to 3c.** Every component has loading, empty, stale and error states. A new sample starts from loading. A settings change on the same sample keeps the previous figure under an "Updating" mark until the new one arrives. The DOM holds roughly the visible set: the help section renders only when opened.
- **Sankey labels.** They are placed as `assets/custom.js` places them (leftmost and rightmost columns to the right of the node, the others to the left), by a function run after plotly draws, not by a MutationObserver.
- **Zero external requests.**
- **Working budgets** apply on `dataset_96x129` (3,100 taxa) and on the small tree:

  | What | Budget |
  |---|---|
  | `GET /taxonomy` at the default settings, 96 samples | at most 64 kB |
  | `GET /taxonomy` at `max_taxa=50` | at most 256 kB |
  | `GET /taxonomy` at `max_taxa=0` | measured and recorded, not budgeted |
  | DOM elements on the page at the default settings, help closed | at most 3,000 |
  | Control change to redrawn chart, default settings, 96 samples | within 300 ms (ruling 1) |
  | Report change to the caption's read count, small tree | within 3 s |
  | Memo hit on `GET /taxonomy` | under 5 ms, checked serially by `scripts/perf/taxonomy_request_time.py --check` |
  | Cold build at the default settings | measured and recorded |

  Every timing is recorded with the 1-minute load average.
- Documentation and code comments use modest scientific language.

## Review Focus

1. **A flextaxd/GTDB database** with a grafted watched organism (*Bacillus_A anthracis* at 4005020, watched as NCBI 1392 with `db_taxid` 4005020), read below the minimum-reads floor and outside the cap. It stays on both charts with its lineage, is filled or outlined in red, and is labelled with its own entry. No row is labelled through a raw taxid on a database whose taxids are not NCBI's. Pinned in Task 4: `test_a_grafted_watched_organism_is_kept_and_labelled` and `test_a_row_is_never_labelled_by_a_raw_taxid_on_a_non_ncbi_database`.
2. **A `kraken_db` that is unset, moved or lacks `inspect.txt`.** The chart is drawn from the report's own parents, the view is `ok`, and nothing raises or logs above DEBUG on every request. Pinned in Task 4: `test_a_missing_database_draws_from_the_reports_parents`.
3. **A hand-edited or stale URL.** Unknown view, preset, levels, domains, a cap not offered, a minimum of 0, -3 or "abc", a repeated parameter, an S1 level under a preset that does not offer it. The response normalises each, states the applied settings, and is never 422 or 500; React shows what was drawn. Pinned in Task 3: `test_every_malformed_setting_normalises_to_its_default`. Also Task 5: `test_a_malformed_query_is_never_an_error`, and Task 6: "shows the applied settings, not the URL's".
4. **The uncapped Sankey and Sunburst at 3,100 species** ("All"). The response is a figure, not an error or a timeout; its size and build time are measured; the page draws it and stays responsive. Pinned in Task 5: `test_uncapped_figure_at_3100_taxa_is_served`, with its size recorded. Also Task 8: `test_uncapped_chart_draws_at_96`, with its time recorded.
5. **The dark colour scheme.** Caption, legend, notes and Sankey labels are readable, and axe passes in both schemes with a figure drawn, including a watched node's label on its red fill. Pinned in Task 6: "uses the theme's text colour for the figure's font", and Task 8: `test_taxonomy_axe_in_both_schemes`.

## File Structure

```
docs/parity/taxonomy.md                    checklist
nanometa_live/
  viewmodels/taxonomy.py                   CHART_LEVEL_ORDER, TAXONOMY_PRESETS, TaxonomySettings,
                                           normalise_taxonomy_settings, min_reads_default,
                                           watched_taxa, LegendItem, TaxonomyView, gather_taxonomy (memo)
  app/tabs/classification_helpers.py       builders return ChartBuild (figure without title/annotations,
                                           caption, legend items); Dash decoration moves out
  app/tabs/taxonomy_render.py (new)        Dash: decorate a ChartBuild/TaxonomyView as today's figure
  app/tabs/classification_tab.py           callbacks call the view model and the renderer
  api/taxonomy.py, api/models/taxonomy.py, api/app.py (wiring)
scripts/dump_api_fixtures.py               + taxonomy fixtures
scripts/perf/taxonomy_request_time.py      serial wall-clock check
frontend/package.json, package-lock.json   plotly.js 3.5.0
frontend/scripts/check-bundle-size.mjs     per-route chunk budgets
frontend/src/charts/plotly.ts, PlotlyFigure.tsx, sankeyLabels.ts (+tests)
frontend/src/taxonomy/                     TaxonomyPage, TaxonomyControls, TaxonomyChart, TaxonomyHelp (+tests), words.ts
tests/test_plotly_versions_agree.py, tests/test_viewmodels_taxonomy.py, tests/test_api_taxonomy.py,
tests/test_taxonomy_dual_rendering.py, tests/fixtures/taxonomy_oracle/, tests/e2e/test_v2_taxonomy.py
```

---

### Task 1: The Taxonomy checklist

**Files:** Create `docs/parity/taxonomy.md`.

- [ ] **Step 1:** write the checklist in the format of `docs/parity/README.md` (`page: Taxonomy`, `dash_tab: classification-tab`, `state: in progress`, prefix `TAX-`). Check each row against the code (`classification_layout.py`, `classification_tab.py`, `classification_helpers.py`, `kraken2_helpers.py`, `assets/custom.js`). The rows:
  - one per visible element and per truthfulness rule of INV-A sections 2, 3, 6 and 7;
  - one per correction C1 to C6;
  - `left out: Phase 4` for the Export button and its dialog;
  - `not ported:` for the hidden `classification-label-reposition` div, with its replacement named.
- [ ] **Step 2:** `pytest tests/test_parity_checklists.py -o addopts=""`; expected PASS.
- [ ] **Step 3:** commit `docs(parity): the Taxonomy checklist`.

---

### Task 2: plotly.js under the /v2 policy

**Files:**
- Modify `frontend/package.json` and `package-lock.json` (`plotly.js` exactly `3.5.0`) and `frontend/scripts/check-bundle-size.mjs`.
- Create `frontend/src/charts/plotly.ts`, `PlotlyFigure.tsx`, `sankeyLabels.ts`, `plotly.d.ts` (the minimal types the wrapper uses; no `@types` package), with tests.
- Create `tests/test_plotly_versions_agree.py`.
- Modify `frontend/src/catalogue/entries.tsx` (one entry drawing a recorded Sankey and Sunburst figure, marked as example data); create `tests/e2e/test_v2_taxonomy.py` with the first browser test.

**Interfaces:**
- Produces `PlotlyFigure({ figure: { data: unknown[]; layout: Record<string, unknown> }, title: string, className?: string, onDrawn?: () => void })`. The wrapper:
  - draws with `Plotly.react` and calls `Plotly.purge` on unmount;
  - resizes with a `ResizeObserver`;
  - overrides `paper_bgcolor` and `plot_bgcolor` (`'rgba(0,0,0,0)'`) and `font.color` (the theme's text colour) at render time;
  - sets `config` to Dash's `CHART_CONFIG` (`app/utils/plotly_theme.py`: mode bar shown; `lasso2d`, `select2d` and `autoScale2d` removed; no logo; responsive) with the Taxonomy graph's `toImageButtonOptions` (`format: 'svg'`, `filename: 'taxonomy_visualization'`, `height: 800`, `width: 1200`, `scale: 2`);
  - calls `placeSankeyLabels(container)` after each `plotly_afterplot`.
- Produces `placeSankeyLabels(root: Element): void`, the rule of `assets/custom.js` `repositionSankeyLabels`.

- [ ] **Step 1: Write the failing tests:**
  - `test_plotly_versions_agree`: the lock file's `node_modules/plotly.js` version equals the version in the header of Python plotly's `package_data/plotly.min.js`.
  - vitest (plain `it(` titles):
    - "places leftmost and rightmost labels after their nodes and the others before" (a fabricated Sankey SVG);
    - "draws the figure it is given and purges it on unmount" (`Plotly` mocked);
    - "overrides only the backgrounds and the font colour";
    - "keeps plotly's download button and drops the logo".
  - The size script fails when a route chunk passes its budget, shown with a deliberately lowered budget and then reverted.
  - Browser: `test_plotly_figure_draws_under_the_csp`: the catalogue entry draws both figures in Chromium; `securitypolicyviolation` events and console errors are none; no external request; the Sankey labels sit as Dash places them.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. Measure the gzip size of the Taxonomy chunks after `build`; set the Taxonomy budget by the rule in Global Constraints; write both budgets into the size script.
  - If plotly.js needs `'unsafe-eval'` or any source outside the policy, stop and report BLOCKED with the violation text. Do not change the policy.
- [ ] **Step 4:** `typecheck`, `lint`, `test`, `build`, `size` (initial bundle unchanged); `NANOMETA_E2E=1 pytest tests/e2e -o addopts=""`.
- [ ] **Step 5:** commit `feat(frontend): a plotly.js partial bundle for figures built in Python`.

---

### Task 3: Settings and the minimum-reads default

**Files:**
- Create `nanometa_live/viewmodels/taxonomy.py` (settings part) and `tests/test_viewmodels_taxonomy.py`.
- Modify `nanometa_live/app/tabs/classification_tab.py`: `scale_min_reads_default` and `update_levels_from_preset` call the view model; `CHART_LEVEL_ORDER` moves.

**Interfaces:**

```python
CHART_LEVEL_ORDER: Tuple[str, ...]                    # ("D","K","P","C","O","F","G","S","S1"), moved
TAXONOMY_PRESETS: Mapping[str, Tuple[str, ...]]       # the dict of update_levels_from_preset; "custom" absent
VIEWS = ("sankey", "sunburst"); MAX_TAXA_CHOICES = (5, 10, 15, 20, 30, 50, 0)
COLOR_CHOICES, HEIGHT_CHOICES, DOMAINS                # the layout's option values, in its order
@dataclass(frozen=True)
class TaxonomySettings:
    view: str; preset: str; levels: Tuple[str, ...]; domains: Tuple[str, ...]
    min_reads: int; max_taxa: int; color: str; height: str
def min_reads_default(config, n_samples: int, aggregate: bool) -> Tuple[int, str]:
    """(value, hint): the configured default_reads_per_level (>= 1; 10 when unset or
    unreadable), raised to max(configured, 5 * n) for an aggregate view of >= 12 samples;
    hint is Dash's placeholder text."""
def normalise_taxonomy_settings(raw: Mapping[str, Any], *, config, n_samples: int,
                                aggregate: bool) -> TaxonomySettings: ...
```

- [ ] **Step 1: Write the failing tests:**
  - `test_presets_are_dashs` (each preset's levels);
  - `test_min_reads_default_follows_the_configured_floor_and_the_aggregate_rule` (configured 10 and 50, 11 and 12 and 96 samples, aggregate and not; each hint text);
  - `test_every_malformed_setting_normalises_to_its_default` (Review Focus 3: each case listed there, plus a list where a scalar is expected);
  - `test_custom_with_no_levels_takes_the_configured_hierarchy`;
  - `test_levels_are_ordered_broadest_first`;
  - `test_no_domain_means_all_four`;
  - `test_dash_callbacks_use_the_view_model` (the two Dash callbacks return what the functions return, with a deliberate break shown failing).
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run with `tests/test_classification_tab_callbacks.py tests/test_classification_tab.py -o addopts=""`.
- [ ] **Step 5:** commit `feat(viewmodels): Taxonomy settings and the minimum-reads default`.

---

### Task 4: The Taxonomy view

**Files:**
- Modify `nanometa_live/viewmodels/taxonomy.py` and `nanometa_live/app/tabs/classification_helpers.py`.
- Create `nanometa_live/app/tabs/taxonomy_render.py`, `tests/fixtures/taxonomy_oracle/` (recorded first, see Step 1) and the tests below.
- Modify the two reset paths, `tests/test_cache_inventory.py` and `tests/test_taxonomy_watched_taxa.py` (import only).

**Interfaces:**

```python
@dataclass(frozen=True)
class LegendItem:
    label: str; color: str; watched: bool = False
@dataclass(frozen=True)
class ChartBuild:                                     # returned by create_sankey_data / create_sunburst_data
    figure: Optional[go.Figure]                       # no title, no annotations; None: nothing to draw
    caption: str                                      # _chart_caption's text, no HTML
    legend_title: str                                 # e.g. "Colour = genus lineage"
    legend: Tuple[LegendItem, ...]
    node_count: int
def watched_taxa(kraken_df, *, profile=None) -> Dict[int, str]: ...   # moved from _watched_taxa;
                                                                     # raises; the view catches (C4)
@dataclass(frozen=True)
class TaxonomyView:
    state: str; message: str                          # ok | no_results | no_output | not_measured | error
    sample: str; settings: TaxonomySettings
    presets: Mapping[str, Tuple[str, ...]]
    min_reads_hint: str
    figure: Optional[Dict[str, Any]]                  # JSON object, None when nothing to draw
    empty_text: Optional[str]                         # "No data matches the selected filters" when ok and None
    caption: str; legend_title: str; legend: Tuple[LegendItem, ...]
    notes: Tuple[str, ...]                            # C2, C4
    node_count: int
def gather_taxonomy(*, config, sample: Optional[str], main_dir: Optional[str],
                    settings: TaxonomySettings, has_output: bool = True,
                    profile=None) -> TaxonomyView: ...  # memo; never raises (C3)
def clear_taxonomy_memo() -> None: ...
def decorate_figure(build_or_view) -> go.Figure: ...    # taxonomy_render.py: title + annotations as today
```

- [ ] **Step 1: Record the oracle, then write the failing tests.**
  - **Oracle first.** Before any builder changes, record Dash's figure JSON from `update_classification_plot` into `tests/fixtures/taxonomy_oracle/`:
    - both views;
    - the presets `standard`, `full` and `subspecies_focus`;
    - caps 10 and 0;
    - lineage and tableau colours;
    - the small tree, a GTDB-shaped tree with a grafted watched organism, and a tree with one unreadable report.
    The oracle is a recorded value, not a live comparison. Commit it on its own.
  - **Tests:**
    - `test_decorated_figure_equals_the_oracle`: `decorate_figure` over the view gives the oracle JSON, key for key;
    - `test_the_api_figure_has_no_title_or_annotations`;
    - `test_each_empty_cause_is_its_own_state` (C1: no folder, no output, report not yet readable, all unclassified);
    - `test_an_unreadable_report_is_stated` (C2);
    - `test_a_builder_failure_is_the_error_state_logged_once` (C3);
    - `test_a_watched_lookup_failure_is_stated` (C4);
    - `test_a_row_is_never_labelled_by_a_raw_taxid_on_a_non_ncbi_database` (C5; if it passes before any change, record that the rule held, per the conditional);
    - `test_a_grafted_watched_organism_is_kept_and_labelled` (Review Focus 1);
    - `test_a_missing_database_draws_from_the_reports_parents` (Review Focus 2);
    - `test_one_build_per_key`;
    - `test_a_hit_does_not_wait_behind_another_keys_build`;
    - `test_concurrent_first_readers_build_once`;
    - `test_memo_is_reset_by_both_paths`;
    - `test_a_watchlist_change_rebuilds`;
    - `test_at_most_32_entries`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. The builders return `ChartBuild`. `create_placeholder_sankey`, `create_empty_sunburst` and `_sankey_info_figure` stay Dash-only, called by `taxonomy_render`.
  - The existing chart tests pass unedited, except those that read the title or annotations. Each of those moves to call `decorate_figure` and is listed in the report.
  - Functions in the code-size baseline must not grow.
- [ ] **Step 4:** run with `tests/test_taxonomy_charts_structure.py tests/test_sankey_build.py tests/test_sunburst_tax_levels.py tests/test_taxonomy_chart_proportions.py tests/test_taxonomy_watched_taxa.py tests/test_cache_inventory.py -o addopts=""`, then the code-size gate.
- [ ] **Step 5:** commits `test(taxonomy): Dash's figures recorded as an oracle` and `feat(viewmodels): the Taxonomy view; empty causes, unreadable reports and errors stated`.

---

### Task 5: Taxonomy routes and fixtures

**Files:**
- Create `nanometa_live/api/taxonomy.py`, `nanometa_live/api/models/taxonomy.py`, `tests/test_api_taxonomy.py` and `scripts/perf/taxonomy_request_time.py`.
- Modify `nanometa_live/api/app.py`, `nanometa_live/api/models/__init__.py`, `scripts/dump_api_fixtures.py`, `docs/api/openapi-v1.json` (generated), `frontend/src/api/schema.d.ts` (generated) and the fixtures.

**Interfaces:**
- `TaxonomyResponse(epoch, results_dir, view: TaxonomyViewModel)` with `from_view`. The figure is `Optional[Dict[str, Any]]`; the settings are a typed model with the offered choices as `Literal`s.
- The routes:
  - one snapshot per response, with the folder handed to the view;
  - `n_samples` from the hub's sample list;
  - the configuration from `session.effective_config(snap.status)`;
  - the sample gate before any loader;
  - an unexpected exception, or a view the response model refuses, answered as the view's error state and logged once per message.

- [ ] **Step 1: Write the failing tests:**
  - one per route for each view state;
  - `test_unknown_sample_is_404_and_calls_no_loader` (`..`, an encoded slash, "All Samples", an old barcode);
  - `test_one_snapshot_per_response`;
  - `test_a_malformed_query_is_never_an_error` (Review Focus 3);
  - `test_payload_budgets_at_96`: at most 64,000 bytes at the defaults and 256,000 at `max_taxa=50`;
  - `test_uncapped_figure_at_3100_taxa_is_served` (Review Focus 4; size printed for the note);
  - `test_routes_add_nothing_to_the_tick` (recording mocks on a real tick);
  - `test_a_memo_hit_does_bounded_work` (no report parse, no figure build);
  - `test_a_view_that_cannot_be_serialised_is_the_error_state`;
  - `test_the_same_failure_is_logged_once`;
  - fixtures `taxonomy.*`: Sankey, Sunburst, watched, rank colours, filtered to nothing, not measured, no output, no results, error, unreadable report.
  - `scripts/perf/taxonomy_request_time.py --check`: median of 20 memo hits at 96 samples under 5 ms; also prints the cold build time at the defaults.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement; regenerate the schema, types and fixtures.
- [ ] **Step 4:** run with `tests/test_api_openapi_snapshot.py tests/test_api_fixtures.py tests/test_state_hub.py tests/test_server_composition.py`; `npm --prefix frontend run check:api`; the serial script.
- [ ] **Step 5:** commit `feat(api): the Taxonomy routes`.

---

### Task 6: The Taxonomy page

**Files:**
- Create in `frontend/src/taxonomy/`: `TaxonomyPage.tsx`, `TaxonomyControls.tsx`, `TaxonomyChart.tsx`, `TaxonomyHelp.tsx`, `words.ts`, `taxonomy.css`, with tests.
- Modify `frontend/src/router.tsx` (lazy `/taxonomy`; its search parameters are the settings, kept as literal text by the router's existing `parseSearch`), `frontend/src/shell/Navigation.tsx` and its test, `frontend/src/api/keys.ts`, `queries.ts`, `events.ts` and `tests/test_frontend_words_match_dash.py`.
- Modify `tests/e2e/test_v2_taxonomy.py` (created in Task 2).

**Interfaces:**
- `INVALIDATES`: `results.changed`, `config.changed` and `samples.changed` invalidate `keys.taxonomyAll`; `run.status` does not.
- The query key holds the sample and the URL's settings text.
- The page keeps the previous data while the settings change on the same sample (`placeholderData` keyed by sample), never across samples.
- Minimum reads: an input with Apply, checked as a positive integer before the URL changes. Every other control changes the URL at once, as Dash redraws at once.

- [ ] **Step 1: Write the failing tests** (plain `it(` titles):
  - "draws the figure the API sends and its caption, legend and notes verbatim";
  - "shows the applied settings, not the URL's" (Review Focus 3);
  - "a watched legend item is marked by its glyph and word, not colour alone";
  - "each state shows its title and message";
  - "a filter that leaves nothing shows the API's sentence and no chart";
  - "a new sample starts from loading, not from the previous sample's chart";
  - "a settings change keeps the previous chart under an Updating mark";
  - "Apply refuses a minimum that is not a positive integer and says why";
  - "the preset sets the levels the API returns; custom shows the level choices";
  - "config.changed and results.changed refetch the chart; run.status does not";
  - "the help section renders only when opened and shows the cited Dash words for the selected view";
  - "uses the theme's text colour for the figure's font" (Review Focus 5);
  - the words fence fails on a planted uncited entry in `taxonomy/words.ts`.
  - Browser: `test_taxonomy_page_loads_with_no_external_request` and axe in both schemes with a figure drawn.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement, in the Dash tab's order (INV-A section 2). The help text is Dash's except the Export tip, which is left out with a checklist row.
- [ ] **Step 4:** run `typecheck`, `lint`, `test`, `build` and `size` (initial bundle unchanged; route chunks within budget); `NANOMETA_E2E=1 pytest tests/e2e -o addopts=""`.
- [ ] **Step 5:** fill the checklist rows; commit `feat(frontend): the Taxonomy page`.

---

### Task 7: Dash renders from the Taxonomy view

**Files:**
- Create `tests/test_taxonomy_dual_rendering.py`.
- Modify `nanometa_live/app/tabs/classification_tab.py` (the plot callback calls `gather_taxonomy` and `taxonomy_render`) and `taxonomy_render.py` (C1 to C4 empty and error rendering in Dash's components).

- [ ] **Step 1: Write the failing tests**, in the form of `tests/test_qc_dual_rendering.py`:
  - `test_dash_draws_the_views_figure`: for each fixture tree and setting, Dash's figure with its title and annotations removed equals the API's figure, and its title and annotation texts carry the view's caption and legend;
  - `test_the_callback_calls_the_view_model_and_no_loader` (patch the loaders in `classification_tab`'s namespace to raise);
  - `test_the_corrections_reach_dash` (C1 to C5: each state's words in Dash's output);
  - `test_the_tab_skips_a_redundant_interval_tick`.
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement. The rules:
  - Every component id, Store, Output and gate stays as it is.
  - The `has_output` argument is the selector's, from `available-samples` against `sample-file-mapping`, as Dash's Organisms caller passes it.
  - The code the view replaces is removed.
  - Existing tests are unedited except patch targets of moved names and tests of removed code, each listed in the report.
- [ ] **Step 4:** run the full suite, the code-size and per-poll gates, the frontend gates and `NANOMETA_E2E=1 pytest tests/e2e -o addopts=""`. Then run the smoke-test skill's tab check of the Taxonomy tab: Sankey and Sunburst, a preset change, no callback exception, a clean console.
- [ ] **Step 5:** commit `feat(taxonomy): the Dash Taxonomy tab renders from the view`.

---

### Task 8: Catalogue entries and browser tests at scale

**Files:** Modify `frontend/src/catalogue/entries.tsx` and its test, and `tests/e2e/test_v2_taxonomy.py`.

- [ ] **Step 1: Write the failing tests:**
  - Catalogue entries for every taxonomy fixture and each component in its states, marked as example data.
  - Browser:
    - `test_taxonomy_dom_budget_at_96`: at most 3,000 elements at the defaults with the help closed; no skeleton left; count unchanged over 1 s.
    - `test_a_control_change_redraws_within_300_ms_at_96`: median of 10 from the change to `plotly_afterplot`, with the load average recorded.
    - `test_a_report_change_reaches_the_caption_within_3_s`: small tree, run active, MutationObserver on the caption.
    - `test_uncapped_chart_draws_at_96`: Review Focus 4; time recorded.
    - `test_sankey_labels_are_placed_as_in_dash`.
    - `test_payload_budgets_in_the_browser`.
    - `test_requests_per_settings_change` (one request; none when revisiting a setting within the cache time).
    - `test_taxonomy_axe_in_both_schemes` (Review Focus 5).
- [ ] **Step 2:** run; expected FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run the e2e suite twice, the frontend gates and `scripts/capture_catalogue.py` (image count).
- [ ] **Step 5:** commit `test(e2e): the Taxonomy page at 96 barcodes; catalogue entries`.

---

### Task 9: Documentation, the finished checklist, measurements

**Files:**
- Modify `docs/parity/taxonomy.md` (`state: complete`), `docs/api-reference.md`, `docs/developer-guide.md`, `frontend/README.md`, `CLAUDE.md` and `CHANGELOG.md`.
- Create `docs/audit/react-taxonomy-phase3d-2026-11-30.md`.

The developer guide gets one paragraph on when a page uses `PlotlyFigure` and when it uses the SVG charts. The rule: a layout Python computes uses `PlotlyFigure`; lines and bars from numbers use the SVG charts.

- [ ] **Step 1:** settle every open row, with tests (the smallest missing test, shown failing first); `tests/test_parity_checklists.py` passes.
- [ ] **Step 2:** write the note, in the sections of plan 3c's note:
  - every budget with its bound, figure, method, date, load average, repetitions and source, including the "All" sizes and times;
  - the corrections, and C5's outcome;
  - the defects found in the Dash tab;
  - the rulings on the spec;
  - the open questions below.
- [ ] **Step 3:** update CLAUDE.md, section "API and state hub", with the rules this plan established, each with its test:
  - the Taxonomy view decided in `viewmodels/taxonomy.py`;
  - the figure without its title, with caption and legend as data;
  - the view memo;
  - plotly.js pinned to Python plotly's version;
  - the route chunk budgets;
  - C1 to C6.

  Add the known limits: the round trip per control change; the "All" payload; the green lineage hue; the lost-render pattern in the Dash callback.
- [ ] **Step 4:** run every gate: full suite, code-size, per-poll, fixtures check, frontend gates, e2e, the wheel with `NANOMETA_REQUIRE_FRONTEND=1` (the wheel now carries the plotly chunk; record its size) and the serial script. Record the results in the note.
- [ ] **Step 5:** commits `test(parity): the Taxonomy checklist complete` and `docs: the Taxonomy page`.

---

## Open questions for the project owner

These are recorded here and in the note. The plan answers none of them.

1. **Server round trip per control change.** With figures built in Python, every control change is a request (ruling 1; budget 300 ms at 96 samples). Is that acceptable? The alternative is to ship each sample's taxon tree (taxid, parent, rank, name, reads, watched) once and build the figures in the browser. That needs the selection rule and the Sankey layout in TypeScript, with a case file per rule.
2. **The green lineage hue.** `LINEAGE_PALETTE` holds a green (`#008300`) among its seven categorical hues, while React keeps green for an earned ALL CLEAR. Keep the validated palette, or replace the hue in both interfaces, which needs re-validation for colour-vision deficiency?
3. **"All" taxa.** Dash offers an uncapped chart (about 3,100 species on a GTDB run). Keep it on the page, with its measured size and time, or cap the largest choice?
4. **Default minimum reads at scale.** The aggregate floor `max(configured, 5 x samples)` from 12 samples up (P1-T04 of 2026-04-28) is carried over. The watched exemption now keeps watched organisms visible under it. Should the rule stay as is?
